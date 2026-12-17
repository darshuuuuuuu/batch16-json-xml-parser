# Batch 16 - Task 4: Parsing JSON & XML Feeds (Life Sciences)

Python scripts that load cold-chain sensor telemetry (JSON) and supplier
Advance Shipping Notices (XML) into PostgreSQL staging tables.

## Scripts

| Script | Input | Target table |
|---|---|---|
| src/parse_json_telemetry.py | cold_chain_telemetry.json | stg_json_cold_chain |
| src/parse_xml_asn.py | supplier_asn.xml | stg_xml_supplier_asn |

## Setup

1. Install the libraries: `pip install -r requirements.txt`
2. Create a PostgreSQL database and user.
3. Copy `config/settings.example.ini` to `config/settings.ini` and set your password.

## Run

```
python src/parse_json_telemetry.py
python src/parse_xml_asn.py
```

Logs are written to `logs/json_xml_parser.log`.

## Business rules

- Temperature below 2.0 °C or above 8.0 °C is marked `EXCURSION_BREACH`.
- Line total = shipped vials x unit cost (USD).
- Each load truncates the table first, so re-running does not create duplicates.

## Results

- JSON: 4 rows loaded, 2 excursions detected.
- XML: 3 rows loaded, total shipment value $162,600.00.