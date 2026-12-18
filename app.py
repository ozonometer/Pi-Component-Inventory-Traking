import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from flask import (
    Flask,
    abort,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)


CATEGORIES = {
    "integrated_circuits": "Integrated Circuits",
    "miscellaneous": "Miscellaneous",
    "transistors": "Transistors",
    "diodes": "Diodes",
    "tubes": "Tubes",
    "modules": "Modules",
}
PACKAGE_CATEGORIES = {
    "integrated_circuits",
    "miscellaneous",
    "transistors",
    "diodes",
}
PACKAGE_OPTIONS = ("Through-Hole", "Surface Mount")
SORT_FIELDS = {"name", "description", "location", "package", "updated"}
SORT_DIRECTIONS = {"asc", "desc"}
MAX_QUANTITY = 2**63 - 1


def format_local_timestamp(value, target_timezone=None):
    """Convert a stored UTC timestamp to local display time, retaining its offset."""
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        return value
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    try:
        local_timestamp = timestamp.astimezone(target_timezone)
        offset = local_timestamp.strftime("%z")
    except (OverflowError, ValueError):
        return value
    if len(offset) == 5:
        offset = f"{offset[:3]}:{offset[3:]}"
    return f"{local_timestamp:%Y-%m-%d %H:%M:%S} UTC{offset}"


@contextmanager
def get_db():
    """Yield a row-aware SQLite connection and close it after the transaction."""
    connection = sqlite3.connect(current_app.config["DATABASE"])
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init_db():
    """Create inventory tables, migrate optional fields, and remove the legacy table."""
    with get_db() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("BEGIN IMMEDIATE")
        for table in CATEGORIES:
            package_column = (
                "package TEXT NOT NULL DEFAULT '',"
                if table in PACKAGE_CATEGORIES
                else ""
            )
            connection.execute(
                f"""CREATE TABLE IF NOT EXISTS {table} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    {package_column}
                    created TEXT,
                    updated TEXT,
                    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0)
                )"""
            )
            columns = {
                row[1] for row in connection.execute(f"PRAGMA table_info({table})")
            }
            if "description" not in columns:
                connection.execute(
                    f"ALTER TABLE {table} ADD COLUMN description TEXT NOT NULL DEFAULT ''"
                )
            if table in PACKAGE_CATEGORIES and "package" not in columns:
                connection.execute(
                    f"ALTER TABLE {table} ADD COLUMN package TEXT NOT NULL DEFAULT ''"
                )
            for timestamp_column in ("created", "updated"):
                if timestamp_column not in columns:
                    connection.execute(
                        f"ALTER TABLE {table} ADD COLUMN {timestamp_column} TEXT"
                    )
        connection.execute("DROP TABLE IF EXISTS notes")


def create_app(test_config=None):
    """Configure the Flask application and initialize its database."""
    app = Flask(__name__)
    app.config.from_mapping(
        DATABASE=os.environ.get(
            "PI_INVENTORY_DATABASE",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.db"),
        )
    )
    if test_config:
        app.config.update(test_config)
    app.add_template_filter(format_local_timestamp, "local_timestamp")

    database_directory = os.path.dirname(app.config["DATABASE"])
    if database_directory:
        os.makedirs(database_directory, exist_ok=True)

    with app.app_context():
        init_db()

    @app.route("/")
    def index():
        """Render category links and optional results from a global search."""
        search = request.args.get("q", "").strip()
        sort, direction = get_sort_options()
        records = (
            sort_records(get_global_records(search), sort, direction) if search else []
        )
        return render_template(
            "index.html",
            categories=CATEGORIES,
            search=search,
            records=records,
            sort=sort,
            direction=direction,
            package_categories=PACKAGE_CATEGORIES,
            show_package=any(
                record["category"] in PACKAGE_CATEGORIES for record in records
            ),
        )

    @app.route("/inventory/<category>")
    def inventory(category):
        """Display a category's records, optionally filtered by text search."""
        category_name = get_category_name(category)
        search = request.args.get("q", "").strip()
        sort, direction = get_sort_options(category)
        records = sort_records(get_records(category, search), sort, direction)
        return render_inventory(
            category,
            category_name,
            records,
            search,
            sort=sort,
            direction=direction,
            add_open=request.args.get("add") == "1",
            record_created=request.args.get("created") == "1",
        )

    @app.route("/inventory/<category>/name-exists")
    def check_record_name(category):
        """Return whether a trimmed record name is already present in inventory."""
        get_category_name(category)
        name = request.args.get("name", "").strip()
        with get_db() as connection:
            exists = record_name_exists(connection, name)
        return jsonify(exists=exists)

    @app.route("/inventory/<category>/add", methods=["POST"])
    def add_record(category):
        """Validate and insert a record, allowing duplicate names with a warning in the UI."""
        category_name = get_category_name(category)
        values, error = validate_record(request.form, category)
        values["upper_case"] = "upper_case" in request.form
        if values["upper_case"]:
            values["name"] = values["name"].upper()
        if error:
            return render_inventory(
                category, category_name, get_records(category, ""), "", values, error
            ), 400
        fields = ["name", "description", "location", "notes"]
        if category in PACKAGE_CATEGORIES:
            fields.append("package")
        fields.append("quantity")
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        timestamp = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
        with get_db() as connection:
            connection.execute(
                f"INSERT INTO {category} ({columns}, created, updated) "
                f"VALUES ({placeholders}, {timestamp}, {timestamp})",
                tuple(values[field] for field in fields),
            )
        return redirect(url_for("inventory", category=category, add="1", created="1"))

    @app.route("/inventory/<category>/<int:record_id>/edit", methods=["GET", "POST"])
    def edit_record(category, record_id):
        """Display or validate and save edits to an existing inventory record."""
        category_name = get_category_name(category)
        record = get_record(category, record_id)
        if request.method == "GET":
            return render_template(
                "record_form.html",
                category=category,
                category_name=category_name,
                record=record,
                values=dict(record),
                error=None,
                package_categories=PACKAGE_CATEGORIES,
                package_options=PACKAGE_OPTIONS,
            )

        values, error = validate_record(request.form, category)
        if error:
            return render_template(
                "record_form.html",
                category=category,
                category_name=category_name,
                record=record,
                values=values,
                error=error,
                package_categories=PACKAGE_CATEGORIES,
                package_options=PACKAGE_OPTIONS,
            ), 400
        fields = ["name", "description", "location", "notes"]
        if category in PACKAGE_CATEGORIES:
            fields.append("package")
        fields.append("quantity")
        assignments = ", ".join(f"{field} = ?" for field in fields)
        assignments += ", updated = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
        with get_db() as connection:
            connection.execute(
                f"UPDATE {category} SET {assignments} WHERE id = ?",
                tuple(values[field] for field in fields) + (record_id,),
            )
        return redirect(url_for("inventory", category=category))

    @app.route("/inventory/<category>/<int:record_id>/delete", methods=["POST"])
    def delete_record(category, record_id):
        """Delete an existing record from its validated inventory category."""
        get_category_name(category)
        get_record(category, record_id)
        with get_db() as connection:
            connection.execute(f"DELETE FROM {category} WHERE id = ?", (record_id,))
        return redirect(url_for("inventory", category=category))

    return app


def get_category_name(category):
    """Return a category's display name or abort for an unsupported category."""
    if category not in CATEGORIES:
        abort(404)
    return CATEGORIES[category]


def get_sort_options(category=None):
    """Return validated sorting options, defaulting unavailable fields to name order."""
    sort = request.args.get("sort", "name")
    direction = request.args.get("direction", "asc")
    if sort not in SORT_FIELDS or (
        sort == "package" and category is not None and category not in PACKAGE_CATEGORIES
    ):
        return "name", "asc"
    if direction not in SORT_DIRECTIONS:
        direction = "asc"
    return sort, direction


def get_records(category, search):
    """Fetch category records, filtering across searchable text fields if requested."""
    sql = f"SELECT {get_record_columns(category)} FROM {category}"
    parameters = ()
    if search:
        search_fields = ["name", "description", "location", "notes"]
        if category in PACKAGE_CATEGORIES:
            search_fields.append("package")
        sql += " WHERE " + " OR ".join(f"{field} LIKE ?" for field in search_fields)
        pattern = f"%{search}%"
        parameters = (pattern,) * len(search_fields)
    sql += " ORDER BY name COLLATE NOCASE, id"
    with get_db() as connection:
        return connection.execute(sql, parameters).fetchall()


def sort_records(records, field, direction):
    """Sort records consistently, treating absent or null field values as empty."""

    def value(record, key):
        try:
            return record[key]
        except (IndexError, KeyError):
            return ""

    def sort_key(record):
        field_value = value(record, field)
        name = value(record, "name")
        category = value(record, "category")
        record_id = value(record, "id")
        return (
            str(field_value or "").casefold(),
            str(name or "").casefold(),
            str(category or ""),
            record_id,
        )

    return sorted(records, key=sort_key, reverse=direction == "desc")


def get_global_records(search):
    """Fetch matching records from every category and retain each source category."""
    records = []
    for category in CATEGORIES:
        for record in get_records(category, search):
            global_record = dict(record)
            global_record["category"] = category
            records.append(global_record)
    return records


def record_name_exists(connection, name):
    """Check every inventory category for a case-insensitive trimmed name match."""
    if not name:
        return False
    for category in CATEGORIES:
        record = connection.execute(
            f"SELECT 1 FROM {category} WHERE lower(trim(name)) = lower(?) LIMIT 1",
            (name.strip(),),
        ).fetchone()
        if record is not None:
            return True
    return False


def get_record(category, record_id):
    """Fetch one category record or abort when the record does not exist."""
    with get_db() as connection:
        record = connection.execute(
            f"SELECT {get_record_columns(category)} FROM {category} WHERE id = ?",
            (record_id,),
        ).fetchone()
    if record is None:
        abort(404)
    return record


def get_latest_modified_record(category):
    """Return the latest record with a known modification timestamp."""
    with get_db() as connection:
        records = connection.execute(
            f"SELECT {get_record_columns(category)} FROM {category} "
            "WHERE updated IS NOT NULL AND trim(updated) != '' "
            "ORDER BY updated DESC, id DESC",
        ).fetchall()
    for record in records:
        try:
            datetime.fromisoformat(record["updated"].replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError):
            continue
        return record
    return None


def get_record_columns(category):
    """Return the selected record fields, including package only where supported."""
    columns = ["id", "name", "description", "location", "notes"]
    if category in PACKAGE_CATEGORIES:
        columns.append("package")
    columns.append("quantity")
    columns.append("updated")
    return ", ".join(columns)


def render_inventory(
    category,
    category_name,
    records,
    search,
    values=None,
    error=None,
    duplicate_name=False,
    sort="name",
    direction="asc",
    add_open=False,
    record_created=False,
):
    """Render a category listing with the add form and any validation feedback."""
    return render_template(
        "inventory.html",
        category=category,
        category_name=category_name,
        records=records,
        search=search,
        sort=sort,
        direction=direction,
        values=values or {
            "name": "",
            "description": "",
            "location": "",
            "notes": "",
            "package": "Through-Hole",
            "quantity": "0",
            "upper_case": True,
        },
        error=error,
        duplicate_name=duplicate_name,
        add_open=add_open,
        record_created=record_created,
        package_categories=PACKAGE_CATEGORIES,
        package_options=PACKAGE_OPTIONS,
        latest_modified_record=get_latest_modified_record(category),
    )


def validate_record(form, category):
    """Normalize submitted fields and validate the required name and quantity."""
    values = {
        "name": form.get("name", "").strip(),
        "description": form.get("description", "").strip(),
        "location": form.get("location", "").strip(),
        "notes": form.get("notes", "").strip(),
        "quantity": form.get("quantity", "").strip(),
    }
    if category in PACKAGE_CATEGORIES:
        values["package"] = form.get("package", "").strip()
        if values["package"] not in ("",) + PACKAGE_OPTIONS:
            return values, "Package must be Through-Hole or Surface Mount."
    if not values["name"]:
        return values, "Name is required."
    try:
        quantity = int(values["quantity"])
    except ValueError:
        return values, f"Quantity must be a whole number from 0 to {MAX_QUANTITY}."
    if quantity < 0 or quantity > MAX_QUANTITY:
        return values, f"Quantity must be a whole number from 0 to {MAX_QUANTITY}."
    values["quantity"] = quantity
    return values, None


app = create_app()


if __name__ == "__main__":
    app.run()
