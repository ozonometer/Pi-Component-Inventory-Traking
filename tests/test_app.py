import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

from app import (
    CATEGORIES,
    MAX_QUANTITY,
    PACKAGE_CATEGORIES,
    PACKAGE_OPTIONS,
    create_app,
    format_local_timestamp,
    get_db,
)


class InventoryAppTests(unittest.TestCase):
    def setUp(self):
        """Create an isolated database, application, and test client."""
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.database_path = os.path.join(self.temporary_directory.name, "inventory.db")
        self.app = create_app({"TESTING": True, "DATABASE": self.database_path})
        self.client = self.app.test_client()

    def tearDown(self):
        """Remove the temporary database directory after each test."""
        self.temporary_directory.cleanup()

    def add_record(self, category, **overrides):
        """Post a record using valid defaults with any requested overrides."""
        values = {
            "name": "Test component",
            "description": "",
            "location": "Box A",
            "notes": "For testing",
            "package": "Through-Hole",
            "quantity": "4",
        }
        values.update(overrides)
        return self.client.post(f"/inventory/{category}/add", data=values)

    def assert_record_order(self, response, names):
        """Assert that table rows appear in the requested name order."""
        content = response.get_data(as_text=True)
        positions = [content.index(f"<td>{name}</td>") for name in names]
        self.assertEqual(sorted(positions), positions)

    def get_sort_links(self, response):
        """Collect labeled sort links and their URLs from a rendered page."""

        class SortLinkCollector(HTMLParser):
            def __init__(self):
                super().__init__()
                self.links = {}

            def handle_starttag(self, tag, attrs):
                attributes = dict(attrs)
                label = attributes.get("aria-label", "")
                if tag == "a" and label.startswith("Sort by "):
                    self.links[label] = attributes["href"]

        parser = SortLinkCollector()
        parser.feed(response.get_data(as_text=True))
        return parser.links

    def test_category_heading_shows_latest_modified_record_summary(self):
        """Show each category's latest record even when search hides that record."""
        older_timestamp = "2024-01-01T12:00:00.000Z"
        latest_timestamp = "2024-01-02T12:00:00.000Z"
        for category in CATEGORIES:
            with self.subTest(category=category):
                older_name = f"Older {category} record"
                latest_name = f"Latest {category} record"
                latest_location = "" if category == "diodes" else "Latest location"
                latest_package = "" if category == "diodes" else "Surface Mount"
                self.add_record(
                    category,
                    name=older_name,
                    location="Old location",
                    package="Through-Hole",
                    quantity="2",
                )
                self.add_record(
                    category,
                    name=latest_name,
                    location=latest_location,
                    package=latest_package,
                    quantity="8",
                )
                with self.app.app_context():
                    with get_db() as connection:
                        connection.execute(
                            f"UPDATE {category} SET updated = CASE name "
                            "WHEN ? THEN ? WHEN ? THEN ? END",
                            (
                                older_name,
                                older_timestamp,
                                latest_name,
                                latest_timestamp,
                            ),
                        )

                response = self.client.get(
                    f"/inventory/{category}",
                    query_string={"q": older_name, "sort": "name", "direction": "desc"},
                )
                self.assertEqual(200, response.status_code)
                self.assertIn(f"{older_name}</td>".encode(), response.data)
                self.assertIn(f"Name:</strong> {latest_name}".encode(), response.data)
                expected_location = latest_location or "Unknown"
                self.assertIn(
                    f"Location:</strong> {expected_location}".encode(), response.data
                )
                self.assertIn(b"Quantity:</strong> 8", response.data)
                self.assertIn(
                    f'<time datetime="{latest_timestamp}">{format_local_timestamp(latest_timestamp)}</time>'.encode(),
                    response.data,
                )
                if category in PACKAGE_CATEGORIES:
                    expected_package = latest_package or "Unknown"
                    self.assertIn(
                        f"Package:</strong> {expected_package}".encode(), response.data
                    )
                else:
                    self.assertNotIn("Package:</strong>".encode(), response.data)
                self.assertNotIn(latest_name.encode() + b"</td>", response.data)
                self.assertIn("latest-record-summary".encode(), response.data)

    def test_category_heading_handles_empty_and_unknown_modified_timestamps(self):
        """Do not present records with missing timestamps as the latest record."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                empty_listing = self.client.get(f"/inventory/{category}")
                self.assertIn(b"No modified records yet.", empty_listing.data)

        self.add_record("diodes", name="Legacy record without timestamp")
        with self.app.app_context():
            with get_db() as connection:
                connection.execute(
                    "UPDATE diodes SET updated = NULL WHERE name = ?",
                    ("Legacy record without timestamp",),
                )

        listing = self.client.get("/inventory/diodes")
        self.assertIn(b"No modified records yet.", listing.data)
        validation_error = self.add_record("diodes", name="", quantity="invalid")
        self.assertEqual(400, validation_error.status_code)
        self.assertIn(b"No modified records yet.", validation_error.data)
        self.assertIn(b"Name is required.", validation_error.data)

    def test_add_form_is_collapsed_and_reopens_with_validation_feedback(self):
        """Keep the add form closed on listings and reveal errors with submitted values."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                response = self.client.get(f"/inventory/{category}")
                self.assertEqual(200, response.status_code)
                self.assertIn(b"<details>", response.data)
                self.assertNotIn(b"<details open>", response.data)

        response = self.add_record(
            "diodes",
            name="",
            description="Retained description",
            location="Retained location",
            notes="Retained notes",
        )
        self.assertEqual(400, response.status_code)
        self.assertIn(b"<details open>", response.data)
        self.assertIn(b"Name is required.", response.data)
        self.assertIn(b'value="Retained location"', response.data)
        self.assertIn(b"Retained description", response.data)
        self.assertIn(b"Retained notes", response.data)

    def test_add_form_stays_open_after_successful_adds_for_all_categories(self):
        """Keep the add form open after adding a record and reset its fields."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                name = f"New {category} record"
                response = self.client.post(
                    f"/inventory/{category}/add",
                    data={"name": name, "quantity": "1"},
                    follow_redirects=True,
                )

                self.assertEqual(200, response.status_code)
                self.assertIn(b"<details open>", response.data)
                self.assertIn(name.encode(), response.data)
                self.assertIn(b'<input id="add-name" name="name" value=""', response.data)

        second_add = self.client.post(
            "/inventory/tubes/add",
            data={"name": "Second tubes record", "quantity": "1"},
            follow_redirects=True,
        )
        self.assertIn(b"<details open>", second_add.data)
        self.assertIn(b"New tubes record", second_add.data)
        self.assertIn(b"Second tubes record", second_add.data)

    def test_record_created_message_only_follows_successful_adds(self):
        """Show the success popup after every valid add, including duplicate names."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                name = f"Popup record {category}"
                created = self.add_record(category, name=name)
                self.assertEqual(302, created.status_code)
                query = parse_qs(urlsplit(created.location).query)
                self.assertEqual(["1"], query.get("add"))
                self.assertEqual(["1"], query.get("created"))

                success_page = self.client.get(created.location)
                self.assertIn(b"Record Created", success_page.data)
                self.assertIn(b'data-show-on-load="true"', success_page.data)
                self.assertIn(
                    b"position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);",
                    success_page.data,
                )

                invalid = self.client.post(
                    f"/inventory/{category}/add",
                    data={"name": f"Invalid {name}", "quantity": "invalid"},
                )
                self.assertEqual(400, invalid.status_code)
                self.assertNotIn(b"record-created-popup", invalid.data)

                duplicate = self.add_record(category, name=name)
                self.assertEqual(302, duplicate.status_code)
                self.assertEqual(["1"], parse_qs(urlsplit(duplicate.location).query).get("created"))
                duplicate_page = self.client.get(duplicate.location)
                self.assertIn(b"Record Created", duplicate_page.data)

    def test_add_quantity_shortcuts_and_manual_quantities_for_all_categories(self):
        """Render eight non-submitting shortcuts and continue accepting manual quantities."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                form = self.client.get(f"/inventory/{category}")
                self.assertEqual(200, form.status_code)
                self.assertIn(
                    b'<input id="add-quantity" type="number" name="quantity" min="0" step="1" value="0" required>',
                    form.data,
                )
                for quantity in range(1, 9):
                    self.assertIn(
                        (
                            f'<button type="button" class="quantity-shortcut" '
                            f'data-quantity-value="{quantity}" aria-label="Set quantity to {quantity}">'
                            f'{quantity}</button>'
                        ).encode(),
                        form.data,
                    )

                name = f"Manual quantity {category}"
                added = self.add_record(category, name=name, quantity="17")
                self.assertEqual(302, added.status_code)
                with self.app.app_context():
                    with get_db() as connection:
                        quantity = connection.execute(
                            f"SELECT quantity FROM {category} WHERE name = ?", (name,)
                        ).fetchone()[0]
                self.assertEqual(17, quantity)

    def test_add_uppercase_option_defaults_and_persists_names(self):
        """Default the checkbox on and honor it when storing new names."""
        class CheckboxCollector(HTMLParser):
            def __init__(self):
                super().__init__()
                self.checkbox = None

            def handle_starttag(self, tag, attrs):
                attributes = dict(attrs)
                if tag == "input" and attributes.get("name") == "upper_case":
                    self.checkbox = attributes

        def checkbox(response):
            parser = CheckboxCollector()
            parser.feed(response.get_data(as_text=True))
            self.assertIsNotNone(parser.checkbox)
            return parser.checkbox

        for category in CATEGORIES:
            with self.subTest(category=category):
                self.assertIn("checked", checkbox(self.client.get(f"/inventory/{category}")))
                response = self.add_record(
                    category, name=f"  {category} aß-1  ", upper_case="on",
                    description="keep Mixed case",
                )
                self.assertEqual(302, response.status_code)
                self.assertEqual(
                    302, self.add_record(category, name=f"{category} mixed Case").status_code
                )
                with self.app.app_context():
                    with get_db() as connection:
                        rows = connection.execute(
                            f"SELECT name, description FROM {category} ORDER BY id"
                        ).fetchall()
                self.assertEqual((f"{category} aß-1".upper(), "keep Mixed case"), tuple(rows[0]))
                self.assertEqual(f"{category} mixed Case", rows[1]["name"])
                self.assertIn("checked", checkbox(self.client.get(f"/inventory/{category}?add=1")))

        with self.app.app_context():
            with get_db() as connection:
                record_id = connection.execute(
                    "SELECT id FROM diodes WHERE name = ?", ("DIODES ASS-1",)
                ).fetchone()[0]
        edited = self.client.post(
            f"/inventory/diodes/{record_id}/edit",
            data={"name": "Edited Mixed", "quantity": "1", "upper_case": "on"},
        )
        self.assertEqual(302, edited.status_code)
        self.assertIn(b"Edited Mixed", self.client.get("/inventory/diodes").data)

        for enabled in (False, True):
            with self.subTest(validation_enabled=enabled):
                data = {"name": "mixed failure", "quantity": "invalid"}
                if enabled:
                    data["upper_case"] = "on"
                response = self.client.post("/inventory/tubes/add", data=data)
                self.assertEqual(400, response.status_code)
                self.assertEqual(enabled, "checked" in checkbox(response))
                expected = "MIXED FAILURE" if enabled else "mixed failure"
                self.assertIn(f'value="{expected}"'.encode(), response.data)

        duplicate = self.add_record("tubes", name="TUBES MIXED CASE", upper_case="on")
        self.assertEqual(302, duplicate.status_code)
        with self.app.app_context():
            with get_db() as connection:
                self.assertEqual(
                    2,
                    connection.execute(
                        "SELECT COUNT(*) FROM tubes WHERE lower(name) = lower(?)",
                        ("TUBES MIXED CASE",),
                    ).fetchone()[0],
                )

        duplicate = self.add_record("tubes", name="tubes mixed case")
        self.assertEqual(302, duplicate.status_code)
        with self.app.app_context():
            with get_db() as connection:
                stored_names = connection.execute(
                    "SELECT name FROM tubes WHERE lower(name) = lower(?) ORDER BY id",
                    ("TUBES MIXED CASE",),
                ).fetchall()
        self.assertEqual(
            ["tubes mixed Case", "TUBES MIXED CASE", "tubes mixed case"],
            [row["name"] for row in stored_names],
        )

    def test_name_check_finds_case_and_whitespace_matches_across_categories(self):
        """Check trimmed, case-insensitive names across all inventory tables."""
        self.add_record("integrated_circuits", name="2N2222")

        duplicate = self.client.get(
            "/inventory/transistors/name-exists", query_string={"name": "  2n2222  "}
        )
        available = self.client.get(
            "/inventory/transistors/name-exists", query_string={"name": "2N2222A"}
        )

        self.assertEqual(200, duplicate.status_code)
        self.assertEqual({"exists": True}, duplicate.get_json())
        self.assertEqual({"exists": False}, available.get_json())
        self.assertEqual(
            404, self.client.get("/inventory/unknown/name-exists").status_code
        )

    def test_duplicate_add_is_allowed_across_categories_and_warning_remains_available(self):
        """Allow matching names globally while retaining the browser warning dialog."""
        self.add_record("integrated_circuits", name="2N2222")

        for category in CATEGORIES:
            with self.subTest(category=category):
                response = self.add_record(
                    category,
                    name="  2n2222  ",
                    description="Retained duplicate description",
                    location="Retained duplicate location",
                    notes="Retained duplicate notes",
                )

                self.assertEqual(302, response.status_code)
                listing = self.client.get(f"/inventory/{category}")
                self.assertIn(b'<dialog id="duplicate-name-dialog"', listing.data)
                self.assertIn(b'data-open-on-load="false"', listing.data)
                self.assertIn(
                    b"Record with the same name already exists", listing.data
                )
                self.assertIn(b">OK</button>", listing.data)

        with self.app.app_context():
            with get_db() as connection:
                for category in CATEGORIES:
                    count = connection.execute(
                        f"SELECT COUNT(*) FROM {category} WHERE lower(trim(name)) = lower(?)",
                        ("2n2222",),
                    ).fetchone()[0]
                    self.assertEqual(2 if category == "integrated_circuits" else 1, count)
                    record = connection.execute(
                        f"SELECT description, location, notes FROM {category} "
                        "WHERE lower(trim(name)) = lower(?) ORDER BY id DESC LIMIT 1",
                        ("2n2222",),
                    ).fetchone()
                    if category != "integrated_circuits":
                        self.assertEqual(
                            (
                                "Retained duplicate description",
                                "Retained duplicate location",
                                "Retained duplicate notes",
                            ),
                            tuple(record),
                        )

        self.assertEqual(302, self.add_record("tubes", name="Unique record").status_code)

    def test_results_include_encoded_google_datasheet_search_link(self):
        """Search Google for each record's name plus datasheet in a safe new tab."""
        name = "2N2222 & AC/DC"
        self.add_record("transistors", name=name)
        response = self.client.get("/inventory/transistors")

        class LinkCollector(HTMLParser):
            def __init__(self):
                super().__init__()
                self.links = []

            def handle_starttag(self, tag, attrs):
                if tag == "a":
                    self.links.append(dict(attrs))

        parser = LinkCollector()
        parser.feed(response.get_data(as_text=True))
        datasheet_link = next(
            link
            for link in parser.links
            if link.get("href", "").startswith("https://www.google.com/search?")
        )

        self.assertIn(b"Find Datasheet", response.data)
        self.assertEqual(
            f"{name} datasheet",
            parse_qs(urlsplit(datasheet_link["href"]).query)["q"][0],
        )
        self.assertEqual("_blank", datasheet_link.get("target"))
        self.assertEqual("noopener noreferrer", datasheet_link.get("rel"))

    def test_modules_table_matches_tubes_and_supports_inventory_ui(self):
        """Create Modules with the Tubes schema and standard category workflows."""
        self.add_record("modules", name="Power module", description="Regulator")

        with self.app.app_context():
            with get_db() as connection:
                modules_columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(modules)")
                }
                tubes_columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(tubes)")
                }
        self.assertEqual(tubes_columns, modules_columns)
        self.assertNotIn("package", modules_columns)

        response = self.client.get("/inventory/modules?q=Regulator")
        self.assertEqual(200, response.status_code)
        self.assertIn(b"Modules", response.data)
        self.assertIn(b"Power module", response.data)
        self.assertIn(b"Regulator", response.data)
        self.assertNotIn(b"Package", response.data)

    def test_miscellaneous_table_matches_integrated_circuits_and_supports_package_workflows(
        self,
    ):
        """Use the Integrated Circuits schema and package behavior for Miscellaneous."""
        with self.app.app_context():
            with get_db() as connection:
                miscellaneous_columns = list(
                    connection.execute("PRAGMA table_info(miscellaneous)")
                )
                integrated_circuits_columns = list(
                    connection.execute("PRAGMA table_info(integrated_circuits)")
                )
        self.assertEqual(integrated_circuits_columns, miscellaneous_columns)

        form = self.client.get("/inventory/miscellaneous")
        self.assertEqual(200, form.status_code)
        self.assertIn(b"Miscellaneous", form.data)
        self.assertIn(b'name="package"', form.data)
        self.assertIn(b'<option value="Through-Hole" selected>', form.data)

        self.assertEqual(
            302,
            self.add_record(
                "miscellaneous",
                name="Miscellaneous component",
                description="Unique miscellaneous search marker",
                package="Surface Mount",
            ).status_code,
        )
        category_search = self.client.get("/inventory/miscellaneous?q=Surface%20Mount")
        self.assertIn(b"Miscellaneous component", category_search.data)
        self.assertIn(b"Surface Mount", category_search.data)

        global_search = self.client.get(
            "/", query_string={"q": "Miscellaneous component"}
        )
        self.assertIn(b"Miscellaneous", global_search.data)
        self.assertIn(b"Miscellaneous component", global_search.data)

        duplicate = self.add_record(
            "integrated_circuits", name="Miscellaneous component"
        )
        self.assertEqual(302, duplicate.status_code)

    def test_startup_creates_miscellaneous_for_existing_database_without_losing_records(
        self,
    ):
        """Migrate an existing inventory database by adding the new category table."""
        existing_database_path = os.path.join(
            self.temporary_directory.name, "existing_inventory.db"
        )
        with sqlite3.connect(existing_database_path) as connection:
            connection.execute(
                """CREATE TABLE integrated_circuits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    location TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    package TEXT NOT NULL DEFAULT '',
                    created TEXT,
                    updated TEXT,
                    quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0)
                )"""
            )
            connection.execute(
                "INSERT INTO integrated_circuits (name, quantity) VALUES (?, ?)",
                ("Preserved IC", 5),
            )

        existing_app = create_app(
            {"TESTING": True, "DATABASE": existing_database_path}
        )
        with existing_app.app_context():
            with get_db() as connection:
                preserved_record = connection.execute(
                    "SELECT name, quantity FROM integrated_circuits"
                ).fetchone()
                miscellaneous_columns = list(
                    connection.execute("PRAGMA table_info(miscellaneous)")
                )
                integrated_circuits_columns = list(
                    connection.execute("PRAGMA table_info(integrated_circuits)")
                )
        self.assertEqual(("Preserved IC", 5), tuple(preserved_record))
        self.assertEqual(integrated_circuits_columns, miscellaneous_columns)

    def test_homepage_global_search_shows_matching_table_and_category_actions(self):
        """Search all categories with existing searchable fields and qualified actions."""
        self.add_record(
            "transistors",
            name="Global transistor",
            description="Cross-category needle",
            package="Surface Mount",
            quantity="42",
        )
        self.add_record(
            "modules",
            name="Global module",
            notes="Cross-category needle",
            quantity="7",
        )

        response = self.client.get("/", query_string={"q": "Cross-category needle"})
        self.assertEqual(200, response.status_code)
        self.assertIn(b'<details class="panel" open>', response.data)
        self.assertLess(
            response.data.index(b'aria-label="Inventory categories"'),
            response.data.index(b'id="global-search-heading"'),
        )
        self.assertIn(b'name="q"', response.data)
        self.assertIn(b"Category", response.data)
        self.assertIn(b"transistors", response.data)
        self.assertIn(b"modules", response.data)
        self.assertIn(b"Global transistor", response.data)
        self.assertIn(b"Global module", response.data)
        self.assertIn(b"Surface Mount", response.data)
        self.assertIn(b'href="/inventory/transistors/1/edit"', response.data)
        self.assertIn(b'href="/inventory/modules/1/edit"', response.data)
        self.assertIn(b'id="delete-dialog-transistors-1"', response.data)
        self.assertIn(b'id="delete-dialog-modules-1"', response.data)
        self.assertIn(b'action="/inventory/transistors/1/delete"', response.data)
        self.assertIn(b'action="/inventory/modules/1/delete"', response.data)

        package_search = self.client.get("/", query_string={"q": "Surface Mount"})
        self.assertIn(b"Global transistor", package_search.data)
        self.assertNotIn(b"Global module", package_search.data)

        self.assertNotIn(b"Global transistor", self.client.get("/?q=42").data)
        self.assertNotIn(b"Global module", self.client.get("/?q=7").data)

    def test_homepage_global_search_displays_category_labels_and_links(self):
        """Show readable category names while linking with their route keys."""
        for category in CATEGORIES:
            self.add_record(
                category,
                name=f"Global result {category}",
                description="Category label marker",
            )

        response = self.client.get("/", query_string={"q": "Category label marker"})
        self.assertEqual(200, response.status_code)
        for category, label in CATEGORIES.items():
            with self.subTest(category=category):
                self.assertIn(
                    f'<td><a href="/inventory/{category}">{label}</a></td>'.encode(),
                    response.data,
                )

    def test_homepage_global_search_only_shows_results_for_nonempty_query(self):
        """Do not turn the homepage into an unfiltered listing without a query."""
        self.add_record("modules", name="Unfiltered module")

        self.assertNotIn(b"Global search results", self.client.get("/").data)
        empty_results = self.client.get("/?q=does-not-exist")
        self.assertIn(b"Global search results (0)", empty_results.data)
        self.assertIn(b"No records matched", empty_results.data)

    def test_category_search_can_sort_each_supported_field_both_directions(self):
        """Sort category results by each requested field and toggle direction."""
        self.add_record(
            "diodes",
            name="Zebra diode",
            description="alpha description",
            location="South shelf",
            package="Through-Hole",
            notes="sort marker",
        )
        self.add_record(
            "diodes",
            name="Alpha diode",
            description="zulu description",
            location="North shelf",
            package="Surface Mount",
            notes="sort marker",
        )
        with self.app.app_context():
            with get_db() as connection:
                connection.execute(
                    "UPDATE diodes SET updated = ? WHERE name = ?",
                    ("2024-01-01T00:00:00.000Z", "Zebra diode"),
                )
                connection.execute(
                    "UPDATE diodes SET updated = ? WHERE name = ?",
                    ("2024-02-01T00:00:00.000Z", "Alpha diode"),
                )

        values = {
            "name": ("Alpha diode", "Zebra diode"),
            "description": ("Zebra diode", "Alpha diode"),
            "location": ("Alpha diode", "Zebra diode"),
            "package": ("Alpha diode", "Zebra diode"),
            "updated": ("Zebra diode", "Alpha diode"),
        }
        for field, ascending_names in values.items():
            for direction, expected_names in (
                ("asc", ascending_names),
                ("desc", tuple(reversed(ascending_names))),
            ):
                with self.subTest(field=field, direction=direction):
                    response = self.client.get(
                        "/inventory/diodes",
                        query_string={"q": "sort marker", "sort": field, "direction": direction},
                    )
                    self.assertEqual(200, response.status_code)
                    self.assert_record_order(response, expected_names)
                    self.assertIn(
                        f'<th scope="col" aria-sort="{"ascending" if direction == "asc" else "descending"}">'.encode(),
                        response.data,
                    )
                    next_direction = "desc" if direction == "asc" else "asc"
                    sort_links = self.get_sort_links(response)
                    direction_label = "descending" if next_direction == "desc" else "ascending"
                    sort_label = "Last Modified" if field == "updated" else field.title()
                    query = parse_qs(
                        urlsplit(sort_links[f"Sort by {sort_label} {direction_label}"]).query
                    )
                    self.assertEqual("sort marker", query["q"][0])
                    self.assertEqual(field, query["sort"][0])
                    self.assertEqual(next_direction, query["direction"][0])

    def test_global_search_sorts_each_field_with_missing_packages_as_empty(self):
        """Sort merged results and treat package-less categories as empty values."""
        self.add_record(
            "transistors",
            name="Global Zebra",
            description="alpha description",
            location="South shelf",
            package="Through-Hole",
            notes="global sort marker",
        )
        self.add_record(
            "modules",
            name="Global Alpha",
            description="zulu description",
            location="North shelf",
            notes="global sort marker",
        )
        self.add_record(
            "diodes",
            name="Global Empty",
            description="middle description",
            location="East shelf",
            package="",
            notes="global sort marker",
        )
        with self.app.app_context():
            with get_db() as connection:
                for category, name, timestamp in (
                    ("transistors", "Global Zebra", "2024-01-01T00:00:00.000Z"),
                    ("diodes", "Global Empty", "2024-02-01T00:00:00.000Z"),
                    ("modules", "Global Alpha", "2024-03-01T00:00:00.000Z"),
                ):
                    connection.execute(
                        f"UPDATE {category} SET updated = ? WHERE name = ?",
                        (timestamp, name),
                    )

        values = {
            "name": ("Global Alpha", "Global Empty", "Global Zebra"),
            "description": ("Global Zebra", "Global Empty", "Global Alpha"),
            "location": ("Global Empty", "Global Alpha", "Global Zebra"),
            "package": ("Global Alpha", "Global Empty", "Global Zebra"),
            "updated": ("Global Zebra", "Global Empty", "Global Alpha"),
        }
        for field, ascending_names in values.items():
            for direction, expected_names in (
                ("asc", ascending_names),
                ("desc", tuple(reversed(ascending_names))),
            ):
                with self.subTest(field=field, direction=direction):
                    response = self.client.get(
                        "/",
                        query_string={"q": "global sort marker", "sort": field, "direction": direction},
                    )
                    self.assertEqual(200, response.status_code)
                    self.assert_record_order(response, expected_names)
                    self.assertIn(
                        f'<th scope="col" aria-sort="{"ascending" if direction == "asc" else "descending"}">'.encode(),
                        response.data,
                    )
                    next_direction = "desc" if direction == "asc" else "asc"
                    sort_links = self.get_sort_links(response)
                    direction_label = "descending" if next_direction == "desc" else "ascending"
                    sort_label = "Last Modified" if field == "updated" else field.title()
                    query = parse_qs(
                        urlsplit(sort_links[f"Sort by {sort_label} {direction_label}"]).query
                    )
                    self.assertEqual("global sort marker", query["q"][0])
                    self.assertEqual(field, query["sort"][0])
                    self.assertEqual(next_direction, query["direction"][0])

        self.assertNotIn(b"Package", self.client.get("/inventory/modules?q=global").data)

    def test_last_modified_displays_unknown_values_and_sorts_nulls_last_by_direction(self):
        """Show a placeholder for legacy timestamps and sort them as empty values."""
        for category in CATEGORIES:
            name = f"Legacy {category} timestamp"
            self.add_record(category, name=name)
            with self.app.app_context():
                with get_db() as connection:
                    connection.execute(
                        f"UPDATE {category} SET updated = NULL WHERE name = ?", (name,)
                    )
            response = self.client.get(f"/inventory/{category}")
            with self.subTest(category=category):
                self.assertEqual(200, response.status_code)
                self.assertIn(b"Last Modified", response.data)
                self.assertIn(b"<td>Unknown</td>", response.data)
                sort_link = self.get_sort_links(response)[
                    "Sort by Last Modified ascending"
                ]
                sort_url = urlsplit(sort_link)
                sort_query = parse_qs(sort_url.query)
                self.assertEqual(f"/inventory/{category}", sort_url.path)
                self.assertEqual("updated", sort_query["sort"][0])
                self.assertEqual("asc", sort_query["direction"][0])

        self.add_record("modules", name="Known early timestamp")
        self.add_record("modules", name="Known late timestamp")
        with self.app.app_context():
            with get_db() as connection:
                connection.execute(
                    "UPDATE modules SET updated = ? WHERE name = ?",
                    ("2024-01-01T00:00:00.000Z", "Known early timestamp"),
                )
                connection.execute(
                    "UPDATE modules SET updated = ? WHERE name = ?",
                    ("2024-02-01T00:00:00.000Z", "Known late timestamp"),
                )

        ascending = self.client.get("/inventory/modules?sort=updated&direction=asc")
        descending = self.client.get("/inventory/modules?sort=updated&direction=desc")
        self.assert_record_order(
            ascending,
            ("Legacy modules timestamp", "Known early timestamp", "Known late timestamp"),
        )
        self.assert_record_order(
            descending,
            ("Known late timestamp", "Known early timestamp", "Legacy modules timestamp"),
        )

    def test_invalid_sort_parameters_fall_back_to_name_ascending(self):
        """Ignore unsupported sort columns and directions without building SQL from them."""
        self.add_record("modules", name="Zebra module")
        self.add_record("modules", name="Alpha module")

        response = self.client.get(
            "/inventory/modules",
            query_string={"sort": "name DESC; DROP TABLE modules", "direction": "sideways"},
        )
        self.assertEqual(200, response.status_code)
        self.assert_record_order(response, ("Alpha module", "Zebra module"))
        self.assertNotIn(b"Package", response.data)

        package_response = self.client.get(
            "/inventory/modules", query_string={"sort": "package", "direction": "desc"}
        )
        self.assertEqual(200, package_response.status_code)
        self.assert_record_order(package_response, ("Alpha module", "Zebra module"))

    def test_delete_dialogs_show_record_confirmation_for_all_categories(self):
        """Render an accessible, record-specific confirmation dialog per category."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                name = f"Delete confirmation {category} <&"
                self.add_record(category, name=name)
                with self.app.app_context():
                    with get_db() as connection:
                        record_id = connection.execute(
                            f"SELECT id FROM {category} WHERE name = ?", (name,)
                        ).fetchone()[0]
                response = self.client.get(f"/inventory/{category}")

                self.assertEqual(200, response.status_code)
                dialog_id = f"delete-dialog-{record_id}"
                title_id = f"delete-dialog-title-{record_id}"
                self.assertIn(
                    f'aria-controls="{dialog_id}"'.encode(), response.data
                )
                self.assertIn(
                    f'<dialog id="{dialog_id}" aria-labelledby="{title_id}">'.encode(),
                    response.data,
                )
                self.assertIn(
                    f'<h2 id="{title_id}">Delete record?</h2>'.encode(), response.data
                )
                self.assertIn(
                    f"Are you sure you want to delete <strong>Delete confirmation {category} &lt;&amp;</strong>?".encode(),
                    response.data,
                )
                self.assertIn(
                    f'<form method="post" action="/inventory/{category}/{record_id}/delete">'.encode(),
                    response.data,
                )
                self.assertIn(b'<form method="dialog">', response.data)
                self.assertNotIn(b"onsubmit=\"return confirm(", response.data)

    def test_search_button_and_clear_link_follow_search_field(self):
        """Place search actions beside the input and retain clear-search behavior."""
        listing = self.client.get("/inventory/diodes")
        searched = self.client.get("/inventory/diodes?q=1N4148")
        for response in (listing, searched):
            with self.subTest(path=response.request.path, query=response.request.query_string):
                self.assertEqual(200, response.status_code)
                start = response.data.index(b'class="search-controls"')
                end = response.data.index(b"</div>", start)
                controls = response.data[start:end]
                self.assertLess(controls.index(b'id="search"'), controls.index(b">Search</button>"))
                self.assertIn(b"class=\"actions\"", controls)
        self.assertNotIn(b"Clear search", listing.data)
        self.assertIn(b"Clear search", searched.data)

    def test_width_toggle_is_available_on_all_pages(self):
        """Verify the shared layout control and both width styles on every page."""
        self.add_record("diodes", name="Width toggle test")
        with self.app.app_context():
            with get_db() as connection:
                record_id = connection.execute(
                    "SELECT id FROM diodes WHERE name = ?", ("Width toggle test",)
                ).fetchone()[0]

        pages = (
            self.client.get("/"),
            self.client.get("/inventory/diodes"),
            self.client.get(f"/inventory/diodes/{record_id}/edit"),
        )
        for response in pages:
            with self.subTest(path=response.request.path):
                self.assertEqual(200, response.status_code)
                self.assertIn(b'id="width-toggle"', response.data)
                self.assertIn(b'aria-pressed="false">Compact</button>', response.data)
                self.assertIn(b"/static/layout.js", response.data)
                self.assertIn(b"max-width: 1200px", response.data)
                self.assertIn(b".full-width .terminal { max-width: none; }", response.data)

    def test_schema_drops_legacy_notes_and_preserves_inventory_on_restart(self):
        """Check schema creation, legacy-table removal, and persisted records."""
        with sqlite3.connect(self.database_path) as connection:
            connection.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, content TEXT)")
        self.app = create_app({"TESTING": True, "DATABASE": self.database_path})
        with sqlite3.connect(self.database_path) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            for category in CATEGORIES:
                columns = {
                    row[1] for row in connection.execute(f"PRAGMA table_info({category})")
                }
                self.assertEqual(
                    {
                        "id",
                        "name",
                        "description",
                        "location",
                        "notes",
                        "quantity",
                        "created",
                        "updated",
                    }
                    | ({"package"} if category in PACKAGE_CATEGORIES else set()),
                    columns,
                )
        self.assertEqual(set(CATEGORIES), tables.intersection(CATEGORIES))
        self.assertNotIn("notes", tables)

        self.add_record("diodes", name="1N4148")
        self.app = create_app({"TESTING": True, "DATABASE": self.database_path})
        response = self.client.get("/inventory/diodes")
        self.assertIn(b"1N4148", response.data)

    def test_existing_tables_receive_optional_columns_without_losing_records(self):
        """Verify optional-column migrations preserve records and are repeatable."""
        legacy_database = os.path.join(self.temporary_directory.name, "legacy.db")
        with sqlite3.connect(legacy_database) as connection:
            for category in CATEGORIES:
                description_column = (
                    ", description TEXT NOT NULL DEFAULT ''"
                    if category == "transistors"
                    else ""
                )
                package_column = (
                    ", package TEXT NOT NULL DEFAULT ''"
                    if category == "transistors"
                    else ""
                )
                created_column = ", created TEXT" if category == "transistors" else ""
                connection.execute(
                    f"""CREATE TABLE {category} (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        name TEXT NOT NULL,
                        location TEXT NOT NULL DEFAULT '',
                        notes TEXT NOT NULL DEFAULT '',
                        quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0)
                        {description_column}
                        {package_column}
                        {created_column}
                    )"""
                )
                if category == "transistors":
                    connection.execute(
                        f"INSERT INTO {category} (name, description, location, notes, quantity, package, created) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (
                            category,
                            "Already migrated",
                            "Shelf B",
                            "In stock",
                            6,
                            "Surface Mount",
                            "2024-01-02T03:04:05.000Z",
                        ),
                    )
                else:
                    connection.execute(
                        f"INSERT INTO {category} (name, location, notes, quantity) "
                        "VALUES (?, ?, ?, ?)",
                        (category, "Shelf B", "In stock", 6),
                    )

        create_app({"TESTING": True, "DATABASE": legacy_database})
        with sqlite3.connect(legacy_database) as connection:
            for category in CATEGORIES:
                with self.subTest(category=category):
                    fields = "name, description, location, notes, quantity"
                    if category in PACKAGE_CATEGORIES:
                        fields += ", package"
                    fields += ", created, updated"
                    record = connection.execute(f"SELECT {fields} FROM {category}").fetchone()
                    expected = (
                        category,
                        "Already migrated" if category == "transistors" else "",
                        "Shelf B",
                        "In stock",
                        6,
                    )
                    if category in PACKAGE_CATEGORIES:
                        expected += ("Surface Mount" if category == "transistors" else "",)
                    expected += (
                        "2024-01-02T03:04:05.000Z" if category == "transistors" else None,
                        None,
                    )
                    self.assertEqual(
                        expected,
                        record,
                    )

        create_app({"TESTING": True, "DATABASE": legacy_database})
        with sqlite3.connect(legacy_database) as connection:
            self.assertEqual(
                ("integrated_circuits", "", None, None),
                connection.execute(
                    "SELECT name, description, created, updated FROM integrated_circuits"
                ).fetchone(),
            )

    def test_created_and_updated_timestamps_are_stored_and_updated_is_displayed(self):
        """Verify timestamp creation, edit behavior, validation, and listing display."""
        old_timestamp = "2000-01-01T00:00:00.000Z"
        for category in CATEGORIES:
            with self.subTest(category=category):
                self.assertEqual(302, self.add_record(category, name=f"{category} timestamp").status_code)
                with self.app.app_context():
                    with get_db() as connection:
                        record = connection.execute(
                            f"SELECT id, created, updated FROM {category} WHERE name = ?",
                            (f"{category} timestamp",),
                        ).fetchone()
                        record_id = record["id"]
                        created = record["created"]
                        self.assertIsNotNone(created)
                        self.assertTrue(created.endswith("Z"))
                        self.assertEqual(created, record["updated"])
                        connection.execute(
                            f"UPDATE {category} SET updated = ? WHERE id = ?",
                            (old_timestamp, record_id),
                        )

                edit_url = f"/inventory/{category}/{record_id}/edit"
                invalid_response = self.client.post(
                    edit_url,
                    data={"name": "", "quantity": "4"},
                )
                self.assertEqual(400, invalid_response.status_code)
                with self.app.app_context():
                    with get_db() as connection:
                        self.assertEqual(
                            old_timestamp,
                            connection.execute(
                                f"SELECT updated FROM {category} WHERE id = ?", (record_id,)
                            ).fetchone()[0],
                        )

                edit_values = {
                    "name": f"{category} timestamp",
                    "description": "",
                    "location": "Box A",
                    "notes": "For testing",
                    "quantity": "4",
                }
                if category in PACKAGE_CATEGORIES:
                    edit_values["package"] = "Through-Hole"
                self.assertEqual(302, self.client.post(edit_url, data=edit_values).status_code)
                with self.app.app_context():
                    with get_db() as connection:
                        updated_record = connection.execute(
                            f"SELECT created, updated FROM {category} WHERE id = ?", (record_id,)
                        ).fetchone()
                self.assertEqual(created, updated_record["created"])
                self.assertNotEqual(old_timestamp, updated_record["updated"])
                self.assertTrue(updated_record["updated"].endswith("Z"))

                listing = self.client.get(f"/inventory/{category}")
                edit_page = self.client.get(edit_url)
                self.assertNotIn(b"created", listing.data.lower())
                self.assertNotIn(b"created", edit_page.data.lower())
                self.assertNotIn(b"updated", edit_page.data.lower())
                display_timestamp = format_local_timestamp(updated_record["updated"])
                self.assertIn(b"Last Modified", listing.data)
                self.assertIn(
                    f'<time datetime="{updated_record["updated"]}">{display_timestamp}</time>'.encode(),
                    listing.data,
                )

    def test_local_timestamp_format_converts_utc_and_includes_offset(self):
        """Convert UTC display values using the target timezone and retain the offset."""
        for timestamp, offset, expected in (
            (
                "2024-01-15T12:30:45.000Z",
                -6,
                "2024-01-15 06:30:45 UTC-06:00",
            ),
            (
                "2024-07-15T12:30:45.000Z",
                -5,
                "2024-07-15 07:30:45 UTC-05:00",
            ),
        ):
            with self.subTest(timestamp=timestamp):
                target_timezone = timezone(timedelta(hours=offset))
                self.assertEqual(
                    expected, format_local_timestamp(timestamp, target_timezone)
                )

        naive_timestamp = "2024-01-15T12:30:45"
        self.assertEqual(
            "2024-01-15 06:30:45 UTC-06:00",
            format_local_timestamp(
                naive_timestamp, timezone(timedelta(hours=-6))
            ),
        )
        self.assertEqual(
            "not-a-timestamp",
            format_local_timestamp("not-a-timestamp"),
        )

        utc_timestamp = datetime.fromisoformat("2024-01-15T12:30:45+00:00")
        local_timestamp = utc_timestamp.astimezone()
        local_offset = local_timestamp.strftime("%z")
        if len(local_offset) == 5:
            local_offset = f"{local_offset[:3]}:{local_offset[3:]}"
        self.assertEqual(
            f"{local_timestamp:%Y-%m-%d %H:%M:%S} UTC{local_offset}",
            format_local_timestamp("2024-01-15T12:30:45.000Z"),
        )

        try:
            from zoneinfo import ZoneInfo

            chicago_timezone = ZoneInfo("America/Chicago")
        except (ImportError, KeyError):
            return
        self.assertEqual(
            "2024-01-15 06:30:45 UTC-06:00",
            format_local_timestamp("2024-01-15T12:30:45.000Z", chicago_timezone),
        )
        self.assertEqual(
            "2024-07-15 07:30:45 UTC-05:00",
            format_local_timestamp("2024-07-15T12:30:45.000Z", chicago_timezone),
        )

    def test_global_search_displays_last_modified_in_local_time(self):
        """Use local display time in global search while retaining the UTC value."""
        name = "Global local-time timestamp"
        self.add_record("modules", name=name)
        timestamp = "2024-01-15T12:30:45.000Z"
        with self.app.app_context():
            with get_db() as connection:
                connection.execute(
                    "UPDATE modules SET updated = ? WHERE name = ?", (timestamp, name)
                )

        response = self.client.get("/?q=Global+local-time+timestamp")
        display_timestamp = format_local_timestamp(timestamp)
        self.assertEqual(200, response.status_code)
        self.assertIn(
            f'<time datetime="{timestamp}">{display_timestamp}</time>'.encode(),
            response.data,
        )

    def test_category_crud_and_data_separation(self):
        """Exercise category isolation and the create, edit, and delete workflows."""
        for category in CATEGORIES:
            with self.subTest(category=category):
                self.assertEqual(302, self.add_record(category, name=category).status_code)
                response = self.client.get(f"/inventory/{category}")
                self.assertIn(category.encode(), response.data)

        circuits = self.client.get("/inventory/integrated_circuits")
        self.assertIn(b"integrated_circuits", circuits.data)
        self.assertNotIn(b"transistors", circuits.data)

        with self.app.app_context():
            with get_db() as connection:
                record_id = connection.execute(
                    "SELECT id FROM diodes WHERE name = ?", ("diodes",)
                ).fetchone()[0]
            edit_url = f"/inventory/diodes/{record_id}/edit"
            edit_page = self.client.get(edit_url)
            self.assertEqual(200, edit_page.status_code)
            self.assertIn(b'name="description"', edit_page.data)
            self.assertEqual(
                302,
                self.client.post(
                    edit_url,
                    data={
                        "name": "Updated diode",
                        "description": "Updated description",
                        "location": "Drawer 2",
                        "notes": "",
                        "quantity": "9",
                    },
                ).status_code,
            )
            diode_list = self.client.get("/inventory/diodes")
            self.assertIn(b"Updated diode", diode_list.data)
            self.assertIn(b"Updated description", diode_list.data)
        self.assertEqual(
            302,
            self.client.post(f"/inventory/diodes/{record_id}/delete").status_code,
        )
        self.assertNotIn(b"Updated diode", self.client.get("/inventory/diodes").data)

    def test_search_checks_text_fields_but_not_id_or_quantity(self):
        """Verify search matches text columns but excludes IDs and quantities."""
        self.add_record(
            "transistors",
            name="2N2222",
            description="Outer packaging",
            location="Shelf marker-place",
            notes="Known-good part",
            quantity="42",
        )
        self.assertIn(b"2N2222", self.client.get("/inventory/transistors?q=2N2222").data)
        self.assertIn(
            b"2N2222", self.client.get("/inventory/transistors?q=packaging").data
        )
        self.assertIn(b"2N2222", self.client.get("/inventory/transistors?q=marker-place").data)
        self.assertIn(b"2N2222", self.client.get("/inventory/transistors?q=good part").data)
        for query in ("42", "1"):
            with self.subTest(query=query):
                response = self.client.get(f"/inventory/transistors?q={query}")
                self.assertIn(b"No records matched", response.data)

    def test_package_choices_crud_search_and_tubes_exclusion(self):
        """Verify package selection persists, searches, and remains absent for tubes."""
        self.add_record("integrated_circuits", name="IC package test", package="Surface Mount")
        response = self.client.get("/inventory/integrated_circuits?q=Surface%20Mount")
        self.assertIn(b"IC package test", response.data)
        self.assertIn(b"Surface Mount", response.data)
        for package in PACKAGE_OPTIONS:
            with self.subTest(package=package):
                self.assertIn(f'<option value="{package}"'.encode(), response.data)

        invalid_name = self.client.post(
            "/inventory/transistors/add",
            data={"name": "", "package": "Surface Mount", "quantity": "1"},
        )
        self.assertEqual(400, invalid_name.status_code)
        self.assertIn(b'value="Surface Mount" selected', invalid_name.data)

        with self.app.app_context():
            with get_db() as connection:
                record_id = connection.execute(
                    "SELECT id FROM integrated_circuits WHERE name = ?", ("IC package test",)
                ).fetchone()[0]
            edit_url = f"/inventory/integrated_circuits/{record_id}/edit"
            edit_page = self.client.get(edit_url)
            self.assertIn(b'value="Surface Mount" selected', edit_page.data)
            self.assertEqual(
                302,
                self.client.post(
                    edit_url,
                    data={
                        "name": "IC package test",
                        "description": "",
                        "location": "Box A",
                        "notes": "For testing",
                        "package": "Through-Hole",
                        "quantity": "4",
                    },
                ).status_code,
            )
            with get_db() as connection:
                self.assertEqual(
                    "Through-Hole",
                    connection.execute(
                        "SELECT package FROM integrated_circuits WHERE id = ?", (record_id,)
                    ).fetchone()[0],
                )

        invalid = self.add_record("diodes", name="Invalid package", package="BGA")
        self.assertEqual(400, invalid.status_code)
        self.assertIn(b"Package must be Through-Hole or Surface Mount", invalid.data)

        tube_page = self.client.get("/inventory/tubes")
        self.assertNotIn(b'name="package"', tube_page.data)
        self.assertNotIn(b"<th scope=\"col\">Package</th>", tube_page.data)
        self.assertEqual(
            302,
            self.add_record("tubes", name="Vacuum tube", package="Surface Mount").status_code,
        )

    def test_add_package_defaults_to_through_hole_and_preserves_submitted_choices(self):
        """Default new forms to Through-Hole while retaining submitted error values."""
        for category in PACKAGE_CATEGORIES:
            with self.subTest(category=category):
                initial = self.client.get(f"/inventory/{category}")
                self.assertEqual(200, initial.status_code)
                self.assertIn(
                    b'<option value="Through-Hole" selected>Through-Hole</option>',
                    initial.data,
                )
                self.assertNotIn(b'<option value="Surface Mount" selected>', initial.data)

                name = f"{category} selected package"
                created = self.add_record(
                    category, name=name, package="Surface Mount", upper_case="on"
                )
                self.assertEqual(302, created.status_code)
                with self.app.app_context():
                    with get_db() as connection:
                        self.assertEqual(
                            "Surface Mount",
                            connection.execute(
                                f"SELECT package FROM {category} WHERE name = ?",
                                (name.upper(),),
                            ).fetchone()[0],
                        )

                reset = self.client.get(created.location)
                self.assertIn(
                    b'<option value="Through-Hole" selected>Through-Hole</option>',
                    reset.data,
                )
                self.assertNotIn(b'<option value="Surface Mount" selected>', reset.data)

                invalid = self.client.post(
                    f"/inventory/{category}/add",
                    data={
                        "name": f"{category} invalid quantity",
                        "package": "Surface Mount",
                        "quantity": "invalid",
                        "upper_case": "on",
                    },
                )
                self.assertEqual(400, invalid.status_code)
                self.assertIn(b'<option value="Surface Mount" selected>', invalid.data)

                duplicate = self.client.post(
                    f"/inventory/{category}/add",
                    data={
                        "name": name,
                        "package": "Surface Mount",
                        "quantity": "1",
                        "upper_case": "on",
                    },
                )
                self.assertEqual(302, duplicate.status_code)
                with self.app.app_context():
                    with get_db() as connection:
                        self.assertEqual(
                            2,
                            connection.execute(
                                f"SELECT COUNT(*) FROM {category} WHERE name = ?",
                                (name.upper(),),
                            ).fetchone()[0],
                        )

    def test_validation_missing_resources_and_category_allowlist(self):
        """Check invalid form values and nonexistent resources return errors."""
        response = self.client.post(
            "/inventory/tubes/add",
            data={
                "name": "",
                "description": "Keep this description",
                "location": "Shelf",
                "notes": "",
                "quantity": "1",
            },
        )
        self.assertEqual(400, response.status_code)
        self.assertIn(b"Name is required", response.data)
        self.assertIn(b"Keep this description", response.data)

        for quantity in ("-1", "1.5", "not a number", "", str(MAX_QUANTITY + 1)):
            with self.subTest(quantity=quantity):
                response = self.client.post(
                    "/inventory/tubes/add",
                    data={"name": "Valid name", "quantity": quantity},
                )
                self.assertEqual(400, response.status_code)

        self.assertEqual(404, self.client.get("/inventory/not-a-category").status_code)
        self.assertEqual(404, self.client.get("/inventory/tubes/999/edit").status_code)
        self.assertEqual(404, self.client.post("/inventory/tubes/999/delete").status_code)

    def test_templates_escape_user_supplied_text(self):
        """Ensure user-provided HTML is escaped before it is rendered."""
        self.add_record(
            "integrated_circuits",
            name="<script>alert(1)</script>",
            description="<img src=x>",
        )
        response = self.client.get("/inventory/integrated_circuits")
        self.assertIn(b"&lt;script&gt;alert(1)&lt;/script&gt;", response.data)
        self.assertIn(b"&lt;img src=x&gt;", response.data)
        self.assertNotIn(b"<script>alert(1)</script>", response.data)
        self.assertNotIn(b"<img src=x>", response.data)

    def test_homepage_links_to_all_categories(self):
        """Verify the homepage links to every configured inventory category."""
        response = self.client.get("/")
        self.assertEqual(200, response.status_code)
        self.assertIn(b'<details class="panel" open>', response.data)
        self.assertLess(
            response.data.index(b'aria-label="Inventory categories"'),
            response.data.index(b'id="global-search-heading"'),
        )
        for label in CATEGORIES.values():
            with self.subTest(category=label):
                self.assertIn(label.encode(), response.data)


if __name__ == "__main__":
    unittest.main()