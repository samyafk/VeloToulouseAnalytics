import os
import shutil
import requests, pandas as pd


def get_env_var(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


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


def get_checks_query(table_name):
    CHECKS = {
        "primary key (id) is unique": f"""
            SELECT COUNT(*) - COUNT(DISTINCT id) FROM {table_name}
        """,
        "no NULL keys": f"""
            SELECT COUNT(*) FROM {table_name}
            WHERE station_id IS NULL OR last_updated IS NULL
        """,
        "station coordinates are not null": f"""
            SELECT COUNT(*) FROM {table_name} WHERE lat IS NULL OR lon IS NULL
        """,
        "station flags are not null": f"""
            SELECT COUNT(*) FROM {table_name} WHERE is_installed IS NULL OR is_renting IS NULL OR is_returning IS NULL
        """,
        "capacity is not null or negative": f"""
            SELECT COUNT(*) FROM {table_name}
            WHERE capacity IS NULL OR capacity < 0
        """,
        "num_mechanical is not null or negative": f"""
            SELECT COUNT(*) FROM {table_name}
            WHERE num_mechanical IS NULL OR num_mechanical < 0
        """,
        "num_electrical is not null or negative": f"""
            SELECT COUNT(*) FROM {table_name}
            WHERE num_electrical IS NULL OR num_electrical < 0
        """,
        "mechanical + electrical = total": f"""
            SELECT COUNT(*) FROM {table_name}
            WHERE num_bikes_available != num_mechanical + num_electrical
        """,
        "last_updated timestamps are plausible": f"""
            SELECT COUNT(*) FROM {table_name}
            WHERE last_updated < TIMESTAMP '2026-01-01' OR last_updated > now() OR last_updated IS NULL
        """,
        "last_reported timestamps are plausible": f"""
            SELECT COUNT(*) FROM {table_name}
            WHERE last_reported < TIMESTAMP '2026-01-01' OR last_reported > now() OR last_reported IS NULL
        """,
    }
    return CHECKS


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


def get_clustering_query(bank_holiday_json_dir, metadata_dir, tisseo_stops_dir):
    
    QUERY = f"""
    WITH parsed AS (
        SELECT
            *,
            date_part('isodow', last_updated) as dow,
            date_part('isodow', last_updated) IN (6, 7) AS is_weekend,
            date_part('hour', last_updated) AS hour,
            date_part('minute', last_updated) AS minute,
            num_bikes_available / (capacity - num_docks_disabled) AS occupancy_rate,
            num_electrical / num_bikes_available AS ebike_share
        FROM stations_history
    ),
    bank_holiday AS (
        SELECT *
        FROM read_json(
            '{bank_holiday_json_dir}'
        )
    ),
    stations_metadata AS (
        SELECT 
            station_id,
            lat,
            lon
        FROM read_parquet(
            '{metadata_dir}'
        )
    ),
    tisseo_stops AS (
        SELECT *
        FROM read_parquet(
            '{tisseo_stops_dir}'
        )
    ),
    distance AS (
        SELECT
        sm.station_id,
        name AS nearest_stop_name,
        mode AS nearest_stop_mode,
        ts.lat AS nearest_stop_lat,
        ts.lon AS nearest_stop_lon,
        ST_Distance_Sphere(
            ST_Point(CAST(sm.lat AS DOUBLE), CAST(sm.lon AS DOUBLE)),
            ST_Point(CAST(ts.lat AS DOUBLE), CAST(ts.lon AS DOUBLE))
        ) AS dst_nearest_stop
        FROM stations_metadata AS sm
        CROSS JOIN tisseo_stops AS ts
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY sm.station_id
            ORDER BY dst_nearest_stop
        ) = 1
    ),
    final AS (
        SELECT *
        FROM parsed AS p
        LEFT JOIN bank_holiday AS bh ON CAST(p.last_updated AS DATE) = bh.holiday_date
    ),
    SELECT
        *  EXCEPT(holiday_date, holiday_name),
        holiday_date IS NOT NULL AS is_holiday,
        holiday_date IS NULL AND NOT is_weekend AS is_working_day,
        cos(2 * pi() * (hour + minute / 60.0) / 24.0) AS time_cos,
        sin(2 * pi() * (hour + minute / 60.0) / 24.0) AS time_sin
    FROM final
    LEFT JOIN distance USING (station_id);
    """

    return QUERY
