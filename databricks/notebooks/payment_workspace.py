# Databricks notebook source
# MAGIC %md
# MAGIC # Two attempts, one payment
# MAGIC **Question** — How much did the customer actually pay for ORD000007?
# MAGIC
# MAGIC Run one cell at a time. This notebook uses a synthetic copy of five fields.
# MAGIC The only persistent writes are a development schema if needed and a scratch Delta table.
# MAGIC No database credentials or external connections are required.

# COMMAND ----------

# 1. Where am I working? Find the catalog assigned to your development workspace.
location = spark.sql("SELECT current_catalog() AS catalog_name, current_schema() AS schema_name")
display(location)
display(spark.sql("SHOW CATALOGS").limit(12))

# COMMAND ----------

# 2. Which schema will hold the exercise? Change these settings only here.
# Leave the catalog blank to use the current catalog from cell 1.
catalog_override = ""
dev_schema = "omnicommerce_dev"
create_dev_schema = True  # Set False for an existing, writable developer schema.
catalog = catalog_override or location.first()["catalog_name"]


def identifier(name):
    if not name.strip() or any(c in name for c in "\r\n\x00"):
        raise ValueError("Check the catalog and development schema names.")
    return "`" + name.replace("`", "``") + "`"


if catalog.lower() in {"system", "samples", "hive_metastore"}:
    raise ValueError("Set catalog_override to your writable development catalog.")
if dev_schema.lower() in {"bronze", "silver", "gold", "audit", "quarantine", "information_schema"}:
    raise ValueError("Choose a separate development schema.")
namespace = f"{identifier(catalog)}.{identifier(dev_schema)}"
target = f"{namespace}.`payment_sample_ord000007`"
display(spark.sql(f"SHOW SCHEMAS IN {identifier(catalog)}").limit(12))
print("Planned scratch table", target)

# COMMAND ----------

# MAGIC %md
# MAGIC **Pause** — Check the destination above. If you cannot create schemas, use an
# MAGIC assigned development schema and set create_dev_schema to False in cell 2.
# MAGIC Verify the DBeaver result before using the sample below.

# COMMAND ----------

# 3. What does one row mean? Each payment ID is a separate attempt.
from decimal import Decimal

sample_rows = [
    ("PAY00000701", "ORD000007", "EWALLET", "FAILED", Decimal("6.14")),
    ("PAY00000702", "ORD000007", "FPX", "PAID", Decimal("6.14")),
]
schema = """
    payment_id STRING, order_id STRING, payment_method STRING,
    payment_status STRING, amount DECIMAL(12,2)
"""
attempts = spark.createDataFrame(sample_rows, schema=schema)
display(attempts.orderBy("payment_id"))

# COMMAND ----------

# 4. Can this column represent money exactly?
attempts.printSchema()

# COMMAND ----------

# 5. Which amounts belong in each measure?
attempts.createOrReplaceTempView("oc_sample_attempts")
metrics_sql = """
SELECT order_id, COUNT(*) AS attempts, COUNT(DISTINCT payment_id) AS distinct_attempts,
       SUM(amount) AS attempted_rm,
       SUM(CASE WHEN payment_status = 'PAID' THEN amount ELSE 0.00 END) AS paid_rm
FROM {relation}
GROUP BY order_id
"""
display(spark.sql(metrics_sql.format(relation="oc_sample_attempts")))

# COMMAND ----------

# 6. Can the workspace create a managed Delta table?
# Reuse a previous table without overwriting or appending. Check it in cell 7.
if create_dev_schema:
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {namespace}")
spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {target}
    USING DELTA AS SELECT * FROM oc_sample_attempts
""")
print("Check this table in Catalog Explorer", target)

# COMMAND ----------

# 7. What is actually in the saved table? Read the permanent name, not the temp view.
stored = spark.table(target)
display(stored.orderBy("payment_id").limit(3))
provider = spark.sql(f"DESCRIBE TABLE EXTENDED {target}").filter("col_name = 'Provider'").first()
if not provider or provider["data_type"].lower() != "delta":
    raise ValueError("Expected a Delta table. Inspect the target and leave it intact.")
if stored.dtypes != attempts.dtypes:
    raise ValueError("Unexpected stored schema. Inspect the scratch table.")
expected = [
    ("PAY00000701", "ORD000007", "EWALLET", "FAILED", Decimal("6.14")),
    ("PAY00000702", "ORD000007", "FPX", "PAID", Decimal("6.14")),
]
observed = [tuple(row) for row in stored.orderBy("payment_id").limit(3).collect()]
if observed != expected:
    raise ValueError("The saved payment rows differ. Check the existing table before retrying.")

# COMMAND ----------

# 8. Do the totals survive the write? Check fields AND totals.
saved_metrics = spark.sql(metrics_sql.format(relation=target))
display(saved_metrics)
control = ("ORD000007", 2, 2, Decimal("12.28"), Decimal("6.14"))
if [tuple(row) for row in saved_metrics.limit(2).collect()] != [control]:
    raise ValueError("The saved finance controls differ.")
print("PASS | scratch Delta readback | 2 attempts | RM12.28 attempted | RM6.14 paid")

# COMMAND ----------

# 9. Copy this generated statement to SQL Editor and run it on your SQL warehouse.
print(f"""SELECT payment_id, order_id, payment_method, payment_status, amount
FROM {target}
ORDER BY payment_id
LIMIT 3;""")

# COMMAND ----------

# MAGIC %md
# MAGIC **Stop here.** Save the DBeaver result and the table readback.
# MAGIC The customer tried twice. Only the FPX attempt succeeded.
# MAGIC A successful readback verifies the workspace exercise. Direct ingestion requires
# MAGIC a separate outbound WSL client and independent source-to-Bronze checks.
