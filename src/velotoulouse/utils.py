import os
from velotoulouse.const import get_checks_query
import shutil

def get_preprocess_query(
        STATIONS_HISTORY_COLUMNS,
        STATIONS_METADATA_COLUMNS,
        NULL_TO_VAL_COLS,
        FINAL_SCHEMA,
        RAW_FILES_DIR,
        METADATA_DIR
    ):
    # Useful to extract mechanical and eletrical bike count from struct column 'data'
    VEHICLE_TYPES_SCHEMA = (
        '{"vehicle_types_available": [{"vehicle_type_id": "VARCHAR", "count": "INTEGER"}]}'
    )

    # Relevant columns to keep
    HISTORY_COLS = ", ".join(STATIONS_HISTORY_COLUMNS)
    METADATA_COLS = ", ".join(STATIONS_METADATA_COLUMNS)

    # Fill null values with 0
    NULL_FILLS = ",\n            ".join(
        f"COALESCE({col}, {value}) AS {col}" for col, value in NULL_TO_VAL_COLS.items()
    )

    # Fill null names and addresses
    NULL_FILLS += """
        ,\n            COALESCE(address, 'STATION ADDRESS UNAVAILABLE') AS address
    """

    # Final schema with strict type
    FINAL_SELECT = ",\n        ".join(
        f"{col}::{dtype} AS {col}" for col, dtype in FINAL_SCHEMA.items()
    )

    QUERY = f"""
        WITH parsed AS ( -- extract vehicle_types_available from data column
            SELECT
                *,
                json_transform(data, '{VEHICLE_TYPES_SCHEMA}').vehicle_types_available AS vehicle_types
            FROM read_parquet('{RAW_FILES_DIR}/*.parquet', union_by_name = true)
        ),
        history AS ( -- create primary_key, extracts mechanical and eletrical bike count & drops duplicates
            SELECT
                CONCAT(station_id, '_', last_updated) AS id,
                list_filter(vehicle_types, lambda v : v.vehicle_type_id == 'mechanical')[1]['count'] AS num_mechanical,
                list_filter(vehicle_types, lambda v : v.vehicle_type_id == 'electrical')[1]['count'] AS num_electrical,
                {HISTORY_COLS}
            FROM parsed
            QUALIFY ROW_NUMBER() OVER (PARTITION BY station_id, last_updated) = 1
        ),
        metadata AS ( -- load stations metadata
            SELECT {METADATA_COLS}
            FROM read_parquet('{METADATA_DIR}', union_by_name = true)
        ),
        joined AS ( -- add stations metadata to the table
            SELECT h.*, m.* EXCLUDE (station_id)
            FROM history AS h
            LEFT JOIN metadata AS m ON h.station_id = m.station_id
        ),
        flagged AS (
            -- flags first: they must see the NULLs before they are filled
            SELECT *, (rental_methods IS NOT NULL) AS credit_card_accepted
            FROM joined
        ),
        casted AS (
            SELECT * REPLACE ( -- cast boolean columns
                CAST(capacity AS INTEGER) AS capacity,
                CAST(is_installed AS BOOLEAN) AS is_installed,
                CAST(is_renting AS BOOLEAN) AS is_renting,
                CAST(is_returning AS BOOLEAN) AS is_returning,
            )
            FROM flagged
        ),
        cleaned AS (
            SELECT * REPLACE ( -- replace null values with 0 for some columns + cast epoch to Timestamp
                (to_timestamp(last_reported) AT TIME ZONE 'UTC') AS last_reported,
                (to_timestamp(last_updated) AT TIME ZONE 'UTC') AS last_updated,
                {NULL_FILLS}
            )
            FROM casted
        )
        SELECT
            {FINAL_SELECT}
        FROM cleaned
        WHERE -- Here we can put some cleaning filters
            last_reported > TIMESTAMP '2026-01-01' AND
            num_mechanical >= 0 AND
            num_electrical >= 0
    """
    return QUERY

def get_env_var(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value



def run_checks(con, table_name):
    failures = {}
    CHECKS = get_checks_query(table_name)
    for name, sql in CHECKS.items():
        bad_rows = con.sql(sql).limit(1).fetchall()[0][0]
        if bad_rows:
            failures[name] = bad_rows
    if failures:
        raise ValueError(f"Data quality checks failed: {failures}")


def check_no_duplicates(con, staging, target):

    # Duplicates inside the batch itself
    inner = con.execute(f"""
        SELECT count(*) FROM (
            SELECT id FROM {staging}
            GROUP BY id HAVING count(*) > 1
        )
    """).fetchone()[0]
    assert inner == 0, f"{inner} duplicate keys within the new batch"

    # Keys that already exist in the target table
    overlap = con.execute(f"""
        SELECT count(*) FROM {staging} s
        JOIN {target} t ON s.id = t.id
    """).fetchone()[0]
    assert overlap == 0, f"{overlap} rows already exist in {target}"


def move_to_folder(source_dir, target_dir):
        
    file_names = os.listdir(source_dir)
        
    for file_name in file_names:
        shutil.move(os.path.join(source_dir, file_name), target_dir)


def get_clustering_query():
    
    QUERY = f"""
    WITH parsed AS (
        SELECT
            *,
            date_part('isodow', last_updated) as dow
        FROM stations_history
    ),
    SELECT
        *,
        dow IN (6, 7) AS is_weekend
    FROM parsed
    """

    return QUERY