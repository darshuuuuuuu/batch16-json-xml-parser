# ******************************************************************************
# * Script Name : parse_json_telemetry.py
# * Task        : Batch 16 Python Task 4 - JSON Cold-Chain Telemetry Parser
# * Purpose     : Flatten nested IoT sensor JSON, flag temperature excursions
# *               and load the rows into PostgreSQL (stg_json_cold_chain)
# * Author      : <your name>
# * Date        : 17-12-2026
# ******************************************************************************
#
# PSEUDOCODE
#   START
#     Set up logging to console and log file
#     Step 1: Read config/settings.ini
#     Step 2: Connect to the database and run the SQL schema file
#     Step 3: Load the JSON file (handle malformed JSON)
#     Step 4: FOR each shipment
#                 FOR each reading
#                     flatten into one record
#                     IF temp < min OR temp > max -> EXCURSION_BREACH
#                     ELSE -> SAFE
#     Step 5: In one transaction, TRUNCATE the table and INSERT all records
#     Log total rows and excursion count
#   END
# ******************************************************************************

import configparser
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

BASE_DIR = Path(__file__).resolve().parents[1]
CONFIG_FILE = BASE_DIR / "config" / "settings.ini"


def setup_logging(log_file):
    """Send log messages to both the console and the log file."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def get_engine(config):
    """Build the PostgreSQL engine from the [database] section."""
    db = config["database"]
    url = URL.create(
        "postgresql+psycopg2",
        username=db["user"],
        password=db["password"],
        host=db["host"],
        port=db.getint("port"),
        database=db["dbname"],
    )
    return create_engine(url)


def flatten_shipments(shipments, min_temp, max_temp):
    """Turn each nested sensor reading into one flat record."""
    records = []
    for item in shipments:
        shipment_id = item.get("shipment_id", "UNKNOWN")
        carrier_name = (item.get("carrier") or {}).get("name", "UNKNOWN")
        route = item.get("route") or {}

        for reading in item.get("readings") or []:
            timestamp = reading.get("timestamp")
            temp = reading.get("temp_celsius")
            if timestamp is None or temp is None:
                logging.warning("Skipped incomplete reading for %s", shipment_id)
                continue

            if temp < min_temp or temp > max_temp:
                status = "EXCURSION_BREACH"
            else:
                status = "SAFE"

            records.append({
                "shipment_id": shipment_id,
                "carrier_name": carrier_name,
                "origin_hub": route.get("origin_hub", "UNKNOWN"),
                "destination_site": route.get("destination_site", "UNKNOWN"),
                "sensor_timestamp": timestamp,
                "temp_celsius": temp,
                "compliance_status": status,
            })
    return records


def main():
    config = configparser.ConfigParser()
    if not config.read(CONFIG_FILE):
        sys.exit(f"Config file not found: {CONFIG_FILE}")

    setup_logging(BASE_DIR / config["paths"]["log_file"])
    logging.info("Script started at %s (parse_json_telemetry.py)",
                 datetime.now().strftime("%d-%m-%Y %H:%M:%S"))

    try:
        min_temp = config.getfloat("compliance", "min_safe_temp_c")
        max_temp = config.getfloat("compliance", "max_safe_temp_c")
        logging.info("step_1: Configuration loaded - completed")

        engine = get_engine(config)
        sql_file = BASE_DIR / config["paths"]["sql_init_file"]
        with engine.begin() as conn:
            conn.exec_driver_sql(sql_file.read_text(encoding="utf-8"))
        logging.info("step_2: Schema initialization - completed")

        json_file = BASE_DIR / config["paths"]["json_input_file"]
        try:
            with json_file.open(encoding="utf-8") as f:
                shipments = json.load(f)
        except json.JSONDecodeError as err:
            logging.error("Malformed JSON file %s: %s", json_file.name, err)
            sys.exit(1)
        logging.info("step_3: JSON ingestion - completed")

        records = flatten_shipments(shipments, min_temp, max_temp)
        logging.info("step_4: Flattening and compliance check - completed")

        insert_sql = text("""
            INSERT INTO stg_json_cold_chain
                (shipment_id, carrier_name, origin_hub, destination_site,
                 sensor_timestamp, temp_celsius, compliance_status)
            VALUES
                (:shipment_id, :carrier_name, :origin_hub, :destination_site,
                 :sensor_timestamp, :temp_celsius, :compliance_status)
        """)
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE stg_json_cold_chain RESTART IDENTITY"))
            if records:
                conn.execute(insert_sql, records)
        logging.info("step_5: Transactional load - completed")

        breaches = sum(r["compliance_status"] == "EXCURSION_BREACH" for r in records)
        logging.info("Total rows persisted: %d | Excursions detected: %d",
                     len(records), breaches)
        logging.info("Script completed at %s",
                     datetime.now().strftime("%d-%m-%Y %H:%M:%S"))
    except Exception:
        logging.exception("Script failed")
        sys.exit(1)


if __name__ == "__main__":
    main()