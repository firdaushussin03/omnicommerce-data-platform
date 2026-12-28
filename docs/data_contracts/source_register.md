# Source register

Each row describes a proposed owner and delivery target. Times use Asia/Kuala_Lumpur for scheduling and UTC for stored instants. All contracts start at v1. The coverage below tracks source examples separately from actual cloud ingestion.

| Feed and owner | One record and identifier | Sample or reference | Extraction and target freshness | When verification fails |
|---|---|---|---|---|
| CRM customers · Customer operations | One customer, customer_id | CUST00001 | MySQL read-only snapshot, hourly | Reject duplicate keys and hold the snapshot |
| CRM addresses · Customer operations | One address, address_id | First address ordered by address_id | Same MySQL transaction as customers, hourly | Hold orphan addresses for review |
| Catalog · Merchandising | One product, product_id | PROD00001 | PostgreSQL snapshot, every 6 hours | Reject schema drift and invalid prices |
| Orders · Sales | One order, order_id | ORD000007 | PostgreSQL snapshot then timestamp and ID polling | Withhold both order and payment cursors |
| Order items · Sales | One order line, order_item_id | OIT000001 | PostgreSQL snapshot, cadence to measure | Stop on orphan keys or line total discrepancies |
| Payments · Finance | One attempt, payment_id | PAY00000701 and PAY00000702 | PostgreSQL snapshot then timestamp and ID polling | Recheck every field and both amounts before grouped publication |
| Inventory · Supply chain | One supplier, warehouse, product and day per delivery version | SUP001 CSV and SUP002 XLSX, Nov 28–30 | Receive original files, daily by 07:00 | Skip identical replay, reject same-version drift, retain corrections |
| Shipments · Logistics | One shipment, shipment_id | SHIP00001 for ORD000001, proposed | Paginated FastAPI snapshot, every 15 minutes | Retry timeouts within a limit and block incomplete page sets |
| Weather · Logistics analytics | One city and observation time per provider | Kuala Lumpur, hourly observation pending | Open-Meteo hourly, keep retrieval time separately | Record missing response and flag stale data |
| Support · Customer care | One ticket and separately versioned attachments, ticket_id and attachment_id | Synthetic JSON ticket with TXT note and PDF pending | File delivery, cadence to agree | Preserve original and restrict access to failed parses |
| Website · Product analytics | One event, event_id | data/samples/website/product_viewed.json | Fixture now, Kafka in Phase 7 | Deduplicate event IDs, handle late arrivals and reject unsupported versions |

Use one read-only repeatable snapshot per database for the eventual full baseline. Record the two snapshot boundaries independently. The polling cadence is still to be measured. The 30-second payment and one-minute order targets in the plan apply to future continuous processing.

## Payment pilot

The first notebook uses five fields. It omits created_at and updated_at deliberately. The eventual source-to-Bronze client must preserve all seven source fields and include source, run, ingestion time, type and stable observation identity. A failed attempt counts toward attempted value only. Compare the stored IDs and fields independently of aggregate checks.

## Evidence still needed

- Confirm owners, contracts, service levels and all six source controls before expanding the historical load.
- Acquire the proposed external samples and exercise timeout, missing-page and parsing failures. The website fixture exercises no transport.
- Keep the old inventory, JSONL and SQLite work available. No local test result establishes cloud publication.
