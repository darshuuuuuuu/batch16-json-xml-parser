# ******************************************************************************
# * Script Name : parse_xml_asn.py
# * Task        : Batch 16 Python Task 4 - XML Supplier ASN Parser
# * Purpose     : Flatten XML shipping notice line items, calculate line totals
# *               and load the rows into PostgreSQL (stg_xml_supplier_asn)
# * Author      : <your name>
# * Date        : 17-12-2026
# ******************************************************************************
#
# PSEUDOCODE
#   START
#     Set up logging to console and log file
#     Step 1: Read config/settings.ini
#     Step 2: Connect to the database and run the SQL schema file
#     Step 3: Parse the XML file (handle malformed XML)
#     Step 4: Read asn_id, supplier and dispatch_date
#             FOR each Item
#                 read values and convert data types
#                 line_total = vials * unit cost
#     Step 5: In one transaction, TRUNCATE the table and INSERT all records
#     Log total rows and shipment value
#   END
# ******************************************************************************

import configparser
import logging
import sys
import xml.etree.ElementTree as ET
from datetime import datetime

from sqlalchemy import text

from parse_json_telemetry import BASE_DIR, CONFIG_FILE, get_engine, setup_logging


def flatten_items(root):
    """Turn each <Item> element into one flat record."""
    header = root.find("ShipmentHeader")
    if header is None:
        raise ValueError("ShipmentHeader tag is missing")

    asn_id = root.get("asn_id")
    supplier_name = root.get("supplier")
    dispatch_date = header.get("dispatch_date")

    records = []
    for item in root.findall("./Items/Item"):
        vials = int(item.findtext("shipped_vials", default="0").strip())
        unit_cost = float(item.findtext("unit_cost_usd", default="0").strip())
        records.append({
            "asn_id": asn_id,
            "supplier_name": supplier_name,
            "dispatch_date": dispatch_date,
            "drug_code": item.findtext("drug_code", default="").strip(),
            "batch_no": item.findtext("batch_no", default="").strip(),
            "shipped_vials": vials,
            "unit_cost_usd": unit_cost,
            "line_total_usd": round(vials * unit_cost, 2),
        })
    return records


def main():
    config = configparser.ConfigParser()
    if not config.read(CONFIG_FILE):
        sys.exit(f"Config file not found: {CONFIG_FILE}")

    setup_logging(BASE_DIR / config["paths"]["log_file"])
    logging.info("Script started at %s (parse_xml_asn.py)",
                 datetime.now().strftime("%d-%m-%Y %H:%M:%S"))

    try:
        xml_file = BASE_DIR / config["paths"]["xml_input_file"]
        sql_file = BASE_DIR / config["paths"]["sql_init_file"]
        logging.info("step_1: Configuration loaded - completed")

        engine = get_engine(config)
        with engine.begin() as conn:
            conn.exec_driver_sql(sql_file.read_text(encoding="utf-8"))
        logging.info("step_2: Schema initialization - completed")

        try:
            root = ET.parse(xml_file).getroot()
        except ET.ParseError as err:
            logging.error("Malformed XML file %s: %s", xml_file.name, err)
            sys.exit(1)
        logging.info("step_3: XML ingestion - completed")

        records = flatten_items(root)
        logging.info("step_4: Line-item flattening and calculation - completed")

        insert_sql = text("""
            INSERT INTO stg_xml_supplier_asn
                (asn_id, supplier_name, dispatch_date, drug_code, batch_no,
                 shipped_vials, unit_cost_usd, line_total_usd)
            VALUES
                (:asn_id, :supplier_name, :dispatch_date, :drug_code, :batch_no,
                 :shipped_vials, :unit_cost_usd, :line_total_usd)
        """)
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE stg_xml_supplier_asn RESTART IDENTITY"))
            if records:
                conn.execute(insert_sql, records)
        logging.info("step_5: Transactional load - completed")

        total_value = sum(r["line_total_usd"] for r in records)
        logging.info("Total rows loaded: %d | Total shipment value: $%s",
                     len(records), f"{total_value:,.2f}")
        logging.info("Script completed at %s",
                     datetime.now().strftime("%d-%m-%Y %H:%M:%S"))
    except Exception:
        logging.exception("Script failed")
        sys.exit(1)


if __name__ == "__main__":
    main()