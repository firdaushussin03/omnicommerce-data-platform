
# OmniCommerce — Business Requirements

## 1. Project Overview

OmniCommerce is a fictional Malaysian e-commerce
and logistics company.

The objective is to build a cloud-based Data Engineering
platform that integrates multiple operational systems
for analytics and reporting.

## 2. Business Requirements

### BR-001: Sales and Revenue
- Calculate daily captured payment amounts.
- Report refunds separately.
- Prevent duplicate payments from inflating revenue.
- Support historical revenue reporting.

### BR-002: Customer Analytics
- Integrate customer profiles with their orders.
- Identify repeat customers.
- Calculate customer spending and order frequency.

### BR-003: Inventory Monitoring
- Process daily supplier inventory files.
- Identify products below their reorder threshold.
- Maintain historical inventory snapshots.

### BR-004: Delivery Performance
- Integrate shipment information from REST APIs.
- Track deliveries and shipment statuses.
- Identify delayed shipments.

### BR-005: Near-Real-Time Analytics
- Process incoming order and payment events.
- Track website clicks and shopping cart activity.
- Measure event-to-analytics processing latency.

## 3. Source Systems

| System | Technology | Data |
|---|---|---|
| E-commerce | PostgreSQL | Orders, payments, products, returns |
| CRM | MySQL | Customers, memberships |
| Inventory | Excel/CSV | Supplier stock reports |
| Logistics | REST API | Shipments and tracking |
| Customer Support | JSON/TXT/PDF | Complaints and tickets |
| Website Events | Google Pub/Sub | Clicks, cart and order events |

## 4. Data Processing Requirements

- Support scheduled batch processing.
- Support streaming event processing.
- Preserve original source data.
- Implement incremental ingestion.
- Validate incoming records.
- Prevent unintended duplicate records.
- Handle pipeline failures and recovery.

## 5. Target Architecture

Cloud Provider: Google Cloud Platform

Cloud Storage: Google Cloud Storage

Data Warehouse: BigQuery

Lakehouse: Databricks Free Edition

Processing: Python, SQL, PySpark

Streaming: Google Pub/Sub, Spark Structured Streaming

Orchestration: Cloud Scheduler, Lakeflow Jobs

Testing: pytest, SQL validation, integration tests

CI/CD: Git, GitHub Actions

## 6. Engineering Objectives

- Build reliable and reproducible pipelines.
- Maintain documented data models.
- Implement data quality and reconciliation checks.
- Track pipeline execution and failures.
- Support idempotent processing and safe recovery.
- Follow cloud security and cost-management practices.
```

### How to save in Nano

After pasting the content:

1. Press `Ctrl + O` to save.
2. Press `Enter` to confirm the filename.
3. Press `Ctrl + X` to exit Nano.

## 3. Verify the document

Run:

<CodeBlock language="bash" editable>
ls -l docs
git status
