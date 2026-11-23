STATIONS_HISTORY_COLUMNS = [
    "num_bikes_available",
    "num_bikes_disabled",
    "num_docks_available",
    "num_docks_disabled",
    "is_installed",
    "is_renting",
    "is_returnin AS is_returning",
    "last_reported",
    "station_id",
    "last_updated",
    "version",
]

STATIONS_METADATA_COLUMNS = [
    "station_id",
    "name",
    "capacity",
    "address",
    "rental_methods",
    "lat",
    "lon"
]

NULL_TO_VAL_COLS = {
    "num_bikes_available": 0,
    "num_bikes_disabled": 0,
    "num_docks_available": 0,
    "num_docks_disabled": 0,
    "capacity": 0,
    "is_installed": False,
    "is_renting": False,
    "is_returning": False
}

FINAL_SCHEMA = { # Col: type
    "id" : "VARCHAR",
    "station_id" : "INTEGER",
    "last_updated" : "TIMESTAMP",
    "last_reported" : "TIMESTAMP",
    "name" : "VARCHAR",
    "capacity" : "INTEGER",
    "num_mechanical" : "INTEGER",
    "num_electrical" : "INTEGER",
    "num_bikes_available" : "INTEGER",
    "num_bikes_disabled" : "INTEGER",
    "num_docks_available" : "INTEGER",
    "num_docks_disabled" : "INTEGER",
    "is_installed" : "BOOLEAN",
    "is_renting" : "BOOLEAN",
    "is_returning" : "BOOLEAN",
    "credit_card_accepted" : "BOOLEAN",
    "address" : "VARCHAR",
    "lat" : "DOUBLE",
    "lon" : "DOUBLE",
    "version" : "VARCHAR",
}

POPUP_CSS = """
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    color: #1f2937;
  }
  .card { padding: 14px 16px 12px; }
  h1 {
    font-size: 16px;
    font-weight: 700;
    margin: 0 0 12px;
    line-height: 1.25;
  }
  .stats { display: flex; gap: 8px; }
  .stat {
    flex: 1;
    text-align: center;
    padding: 8px 4px;
    border-radius: 10px;
    background: #f3f4f6;
  }
  .stat .value { font-size: 22px; font-weight: 700; line-height: 1; }
  .stat .label {
    font-size: 10px;
    margin-top: 4px;
    text-transform: uppercase;
    letter-spacing: .04em;
    color: #6b7280;
  }
  .mech .value { color: #16a34a; }
  .elec .value { color: #2563eb; }
  .dock .value { color: #d97706; }
  .stat.empty .value { color: #dc2626; }
  .bar {
    display: flex;
    height: 6px;
    border-radius: 3px;
    overflow: hidden;
    background: #e5e7eb;
    margin: 12px 0 8px;
  }
  .bar span { display: block; height: 100%; }
  .footer { font-size: 11px; color: #9ca3af; text-align: right; }
</style>
"""