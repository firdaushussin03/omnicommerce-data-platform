# Databricks payment pilot

## Goal

Explain why two attempts of RM6.14 produced RM6.14 paid. Finish by reading the two sample rows from a managed Delta table. This is a workspace exercise. The source query and notebook are independent.

## 1. Read the source

Open the development PostgreSQL connection in DBeaver at 127.0.0.1 port 5439. Open a new SQL editor on that connection. Copy the contents of `sql/postgresql/validation/17_inspect_payment_pilot.sql` from VS Code. Highlight one statement at a time and use Ctrl+Enter.

Check the database name before reading the rows. Retain the two-row result and the one-row control. If the seed check shows REVIEW, stop and inspect the actual history. Keep the source intact.

| Payment ID | Order ID | Method | Status | RM |
|---|---|---|---|---:|
| PAY00000701 | ORD000007 | EWALLET | FAILED | 6.14 |
| PAY00000702 | ORD000007 | FPX | PAID | 6.14 |

## 2. Open the notebook through Git

Keep the WSL checkout as the usual editing location. Use GitHub to transfer committed code to your own Databricks Git folder. Changes stay local to each checkout until you push and pull. The Delta table lives in the workspace catalog, outside Git.

1. From the existing feature/databricks-payment-pilot branch, review and commit the five pilot files and push the branch to GitHub. Keep .env, credentials, checkpoints, raw data and local outputs outside Git.
2. In Databricks, check Settings → Linked accounts and connect the correct GitHub account if needed. Grant the GitHub app access to this repository only where available.
3. In Workspace → Users → your home folder, choose Create → Git folder. Use the existing GitHub URL https://github.com/firdaushussin03/omnicommerce-data-platform.git. If you already have a Git folder for this repository, reuse it.
4. Open the Git menu in that checkout, select feature/databricks-payment-pilot and pull. Confirm that the latest commit matches GitHub. Open `databricks/notebooks/payment_workspace.py` in the checkout.
5. For subsequent edits, push from WSL and pull in Databricks. If you edit in Databricks, commit and push there first, then pull in WSL before continuing. Review any local edits before switching branches.

## 3. Learn the workspace

1. Confirm the notebook is open in the feature branch. Skip standalone notebook import.
2. Open the notebook on serverless compute. Run one numbered cell at a time. In cells 1–2, find your catalog and check the planned destination. Leave catalog_override empty if your current catalog is writable. Otherwise enter the assigned catalog name in cell 2 and rerun it.
3. Cells 3–5 show the synthetic rows, their types and the aggregate. Check for decimal(12,2), two distinct attempts, RM12.28 attempted and RM6.14 paid.
4. Cell 6 creates a development schema if needed and a managed scratch table. If schema creation is unavailable, use an assigned writable development schema and set create_dev_schema to False in cell 2. Leave all production schemas alone.
5. Cells 7–8 read the permanent table by name, verify its format, check fields and compute the totals again. An existing table is reused. A conflicting table fails validation. Inspect it without deleting anything.
6. Open the table in Catalog Explorer. Copy the statement printed by cell 9 to SQL Editor, select the available SQL warehouse and execute it. Find that statement in Query History. A warehouse error is separate from notebook success. Record both outcomes. If quota is exhausted, stop and resume when compute is available.

## 4. Keep a small evidence record

| Check | Observed result |
|---|---|
| Date, development database and source row count | Pending |
| Source IDs, methods and statuses | Pending |
| Attempted RM and paid RM | Pending |
| Notebook compute and catalog permissions | Pending |
| Scratch table readback and exact field check | Pending |
| SQL warehouse query and Query History | Pending |
| Quota or permission issues | Pending |

Keep screenshots private and crop out account identifiers. No secrets, workspace URLs or personal credentials belong in Git. No local raw export, checkpoint reset, database grant or connector installation is required.

## Stop here

The next proof uses a WSL client that reads PostgreSQL and sends the real rows to an isolated Bronze pilot. Only independent target checks and repeat delivery can establish that result.

[Databricks Git folders](https://docs.databricks.com/aws/en/repos/git-operations-with-repos) · [Free Edition limits](https://docs.databricks.com/aws/en/getting-started/free-edition-limitations)
