# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "{{LAKEHOUSE_ID}}",
# META       "default_lakehouse_name": "{{LAKEHOUSE_NAME}}",
# META       "default_lakehouse_workspace_id": "{{WORKSPACE_ID}}"
# META     }
# META   }
# META }

# MARKDOWN ********************

# # Ingest AdventureWorksDW → star schema (sales + inventory)
# 
# Source: public Fabric sample container `https://fabrictutorialdata.blob.core.windows.net/sampledata/AdventureWorksDW/`
# (UTF-16, pipe-delimited, no header row).
# 
# Output Delta tables in the default lakehouse:
# 
# | Layer | Tables |
# |---|---|
# | Dimensions | `dim_date`, `dim_product`, `dim_customer`, `dim_reseller`, `dim_sales_territory`, `dim_promotion`, `dim_employee`, `dim_currency` |
# | Facts | `fact_internet_sales`, `fact_reseller_sales`, `fact_product_inventory`, `fact_sales_quota` |
# | Aggregates | `agg_inventory_status` (latest stock, days of supply, reorder flag) |

# CELL ********************

import pandas as pd
from pyspark.sql import functions as F

SOURCE = "https://fabrictutorialdata.blob.core.windows.net/sampledata/AdventureWorksDW"
spark.conf.set("spark.sql.execution.arrow.pyspark.enabled", "true")

# Column layout of the headerless source files (AdventureWorksDW schema)
COLUMNS = {
    "DimDate": ["DateKey", "FullDateAlternateKey", "DayNumberOfWeek", "EnglishDayNameOfWeek", "SpanishDayNameOfWeek",
                "FrenchDayNameOfWeek", "DayNumberOfMonth", "DayNumberOfYear", "WeekNumberOfYear", "EnglishMonthName",
                "SpanishMonthName", "FrenchMonthName", "MonthNumberOfYear", "CalendarQuarter", "CalendarYear",
                "CalendarSemester", "FiscalQuarter", "FiscalYear", "FiscalSemester"],
    "DimProduct": ["ProductKey", "ProductAlternateKey", "ProductSubcategoryKey", "WeightUnitMeasureCode",
                   "SizeUnitMeasureCode", "EnglishProductName", "SpanishProductName", "FrenchProductName",
                   "StandardCost", "FinishedGoodsFlag", "Color", "SafetyStockLevel", "ReorderPoint", "ListPrice",
                   "Size", "SizeRange", "Weight", "DaysToManufacture", "ProductLine", "DealerPrice", "Class", "Style",
                   "ModelName", "LargePhoto", "EnglishDescription", "FrenchDescription", "ChineseDescription",
                   "ArabicDescription", "HebrewDescription", "ThaiDescription", "GermanDescription",
                   "JapaneseDescription", "TurkishDescription", "StartDate", "EndDate", "Status"],
    "DimProductSubcategory": ["ProductSubcategoryKey", "ProductSubcategoryAlternateKey",
                              "EnglishProductSubcategoryName", "SpanishProductSubcategoryName",
                              "FrenchProductSubcategoryName", "ProductCategoryKey"],
    "DimProductCategory": ["ProductCategoryKey", "ProductCategoryAlternateKey", "EnglishProductCategoryName",
                           "SpanishProductCategoryName", "FrenchProductCategoryName"],
    "DimCustomer": ["CustomerKey", "GeographyKey", "CustomerAlternateKey", "Title", "FirstName", "MiddleName",
                    "LastName", "NameStyle", "BirthDate", "MaritalStatus", "Suffix", "Gender", "EmailAddress",
                    "YearlyIncome", "TotalChildren", "NumberChildrenAtHome", "EnglishEducation", "SpanishEducation",
                    "FrenchEducation", "EnglishOccupation", "SpanishOccupation", "FrenchOccupation", "HouseOwnerFlag",
                    "NumberCarsOwned", "AddressLine1", "AddressLine2", "Phone", "DateFirstPurchase",
                    "CommuteDistance"],
    "DimGeography": ["GeographyKey", "City", "StateProvinceCode", "StateProvinceName", "CountryRegionCode",
                     "EnglishCountryRegionName", "SpanishCountryRegionName", "FrenchCountryRegionName", "PostalCode",
                     "SalesTerritoryKey", "IpAddressLocator"],
    "DimReseller": ["ResellerKey", "GeographyKey", "ResellerAlternateKey", "Phone", "BusinessType", "ResellerName",
                    "NumberEmployees", "OrderFrequency", "OrderMonth", "FirstOrderYear", "LastOrderYear",
                    "ProductLine", "AddressLine1", "AddressLine2", "AnnualSales", "BankName", "MinPaymentType",
                    "MinPaymentAmount", "AnnualRevenue", "YearOpened"],
    "DimSalesTerritory": ["SalesTerritoryKey", "SalesTerritoryAlternateKey", "SalesTerritoryRegion",
                          "SalesTerritoryCountry", "SalesTerritoryGroup", "SalesTerritoryImage"],
    "DimPromotion": ["PromotionKey", "PromotionAlternateKey", "EnglishPromotionName", "SpanishPromotionName",
                     "FrenchPromotionName", "DiscountPct", "EnglishPromotionType", "SpanishPromotionType",
                     "FrenchPromotionType", "EnglishPromotionCategory", "SpanishPromotionCategory",
                     "FrenchPromotionCategory", "StartDate", "EndDate", "MinQty", "MaxQty"],
    "DimEmployee": ["EmployeeKey", "ParentEmployeeKey", "EmployeeNationalIDAlternateKey",
                    "ParentEmployeeNationalIDAlternateKey", "SalesTerritoryKey", "FirstName", "LastName",
                    "MiddleName", "NameStyle", "Title", "HireDate", "BirthDate", "LoginID", "EmailAddress", "Phone",
                    "MaritalStatus", "EmergencyContactName", "EmergencyContactPhone", "SalariedFlag", "Gender",
                    "PayFrequency", "BaseRate", "VacationHours", "SickLeaveHours", "CurrentFlag", "SalesPersonFlag",
                    "DepartmentName", "StartDate", "EndDate", "Status", "EmployeePhoto"],
    "DimCurrency": ["CurrencyKey", "CurrencyAlternateKey", "CurrencyName"],
    "FactInternetSales": ["ProductKey", "OrderDateKey", "DueDateKey", "ShipDateKey", "CustomerKey", "PromotionKey",
                          "CurrencyKey", "SalesTerritoryKey", "SalesOrderNumber", "SalesOrderLineNumber",
                          "RevisionNumber", "OrderQuantity", "UnitPrice", "ExtendedAmount", "UnitPriceDiscountPct",
                          "DiscountAmount", "ProductStandardCost", "TotalProductCost", "SalesAmount", "TaxAmt",
                          "Freight", "CarrierTrackingNumber", "CustomerPONumber", "OrderDate", "DueDate", "ShipDate"],
    "FactResellerSales": ["ProductKey", "OrderDateKey", "DueDateKey", "ShipDateKey", "ResellerKey", "EmployeeKey",
                          "PromotionKey", "CurrencyKey", "SalesTerritoryKey", "SalesOrderNumber",
                          "SalesOrderLineNumber", "RevisionNumber", "OrderQuantity", "UnitPrice", "ExtendedAmount",
                          "UnitPriceDiscountPct", "DiscountAmount", "ProductStandardCost", "TotalProductCost",
                          "SalesAmount", "TaxAmt", "Freight", "CarrierTrackingNumber", "CustomerPONumber",
                          "OrderDate", "DueDate", "ShipDate"],
    "FactProductInventory": ["ProductKey", "DateKey", "MovementDate", "UnitCost", "UnitsIn", "UnitsOut",
                             "UnitsBalance"],
    "FactSalesQuota": ["SalesQuotaKey", "EmployeeKey", "DateKey", "CalendarYear", "CalendarQuarter",
                       "SalesAmountQuota", "Date"],
}

# Large binary/hex columns we never load
SKIP = {"LargePhoto", "SalesTerritoryImage", "EmployeePhoto"}


def read_source(name):
    cols = COLUMNS[name]
    df = pd.read_csv(f"{SOURCE}/{name}.csv", sep="|", header=None, names=cols, encoding="utf-16",
                     dtype=str, keep_default_na=False, na_values=[""], quoting=3,
                     usecols=[c for c in cols if c not in SKIP])
    print(f"{name}: {len(df):,} rows")
    return df


def to_num(df, cols, kind="float"):
    for c in cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
        if kind == "int":
            df[c] = df[c].astype("Int64")
    return df


def to_date(df, cols):
    for c in cols:
        df[c] = pd.to_datetime(df[c], errors="coerce").dt.date
    return df


def save(pdf, table):
    sdf = spark.createDataFrame(pdf.astype(object).where(pd.notnull(pdf), None))
    sdf.write.mode("overwrite").option("overwriteSchema", "true").format("delta").saveAsTable(table)
    print(f"  -> {table}: {sdf.count():,} rows")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Dimensions

# CELL ********************

# dim_date
d = read_source("DimDate")
d = to_num(d, ["DateKey", "DayNumberOfWeek", "DayNumberOfMonth", "DayNumberOfYear", "WeekNumberOfYear",
               "MonthNumberOfYear", "CalendarQuarter", "CalendarYear", "CalendarSemester", "FiscalQuarter",
               "FiscalYear", "FiscalSemester"], "int")
d = to_date(d, ["FullDateAlternateKey"])
dim_date = pd.DataFrame({
    "date_key": d.DateKey, "date": d.FullDateAlternateKey, "day_name": d.EnglishDayNameOfWeek,
    "day_of_week": d.DayNumberOfWeek, "day_of_month": d.DayNumberOfMonth, "day_of_year": d.DayNumberOfYear,
    "week_of_year": d.WeekNumberOfYear, "month_number": d.MonthNumberOfYear, "month_name": d.EnglishMonthName,
    "year_month": d.CalendarYear.astype(str) + "-" + d.MonthNumberOfYear.astype(str).str.zfill(2),
    "calendar_quarter": d.CalendarQuarter, "calendar_year": d.CalendarYear, "calendar_semester": d.CalendarSemester,
    "fiscal_quarter": d.FiscalQuarter, "fiscal_year": d.FiscalYear, "fiscal_semester": d.FiscalSemester,
})
save(dim_date, "dim_date")

# dim_product (flattened with subcategory and category)
p = read_source("DimProduct")
sc = read_source("DimProductSubcategory")
pc = read_source("DimProductCategory")
p = to_num(p, ["ProductKey", "ProductSubcategoryKey", "SafetyStockLevel", "ReorderPoint", "DaysToManufacture",
               "FinishedGoodsFlag"], "int")
p = to_num(p, ["StandardCost", "ListPrice", "DealerPrice", "Weight"])
p = to_date(p, ["StartDate", "EndDate"])
sc = to_num(sc, ["ProductSubcategoryKey", "ProductCategoryKey"], "int")
pc = to_num(pc, ["ProductCategoryKey"], "int")
p = p.merge(sc[["ProductSubcategoryKey", "EnglishProductSubcategoryName", "ProductCategoryKey"]],
            on="ProductSubcategoryKey", how="left") \
     .merge(pc[["ProductCategoryKey", "EnglishProductCategoryName"]], on="ProductCategoryKey", how="left")
dim_product = pd.DataFrame({
    "product_key": p.ProductKey, "product_code": p.ProductAlternateKey, "product_name": p.EnglishProductName,
    "category": p.EnglishProductCategoryName.fillna("Components & Parts (uncategorized)"),
    "subcategory": p.EnglishProductSubcategoryName.fillna("Uncategorized"),
    "model_name": p.ModelName, "color": p.Color, "size": p.Size, "size_range": p.SizeRange, "weight": p.Weight,
    "product_line": p.ProductLine.str.strip().map({"R": "Road", "M": "Mountain", "T": "Touring", "S": "Standard"}),
    "class": p.Class.str.strip().map({"H": "High", "M": "Medium", "L": "Low"}),
    "style": p.Style.str.strip().map({"W": "Womens", "M": "Mens", "U": "Universal"}),
    "standard_cost": p.StandardCost, "list_price": p.ListPrice, "dealer_price": p.DealerPrice,
    "list_margin": p.ListPrice - p.StandardCost,
    "list_margin_pct": ((p.ListPrice - p.StandardCost) / p.ListPrice).round(4),
    "safety_stock_level": p.SafetyStockLevel, "reorder_point": p.ReorderPoint,
    "days_to_manufacture": p.DaysToManufacture, "is_finished_good": p.FinishedGoodsFlag == 1,
    "description": p.EnglishDescription, "status": p.Status.fillna("Historical"),
    "start_date": p.StartDate, "end_date": p.EndDate,
})
save(dim_product, "dim_product")

# geography (used to enrich customer and reseller)
g = read_source("DimGeography")
g = to_num(g, ["GeographyKey", "SalesTerritoryKey"], "int")
geo = g.rename(columns={"City": "city", "StateProvinceName": "state_province",
                        "EnglishCountryRegionName": "country", "PostalCode": "postal_code"})[
    ["GeographyKey", "city", "state_province", "country", "postal_code"]]

# dim_customer (no contact PII: e-mail, phone and street address are dropped)
c = read_source("DimCustomer")
c = to_num(c, ["CustomerKey", "GeographyKey", "TotalChildren", "NumberChildrenAtHome", "HouseOwnerFlag",
               "NumberCarsOwned"], "int")
c = to_num(c, ["YearlyIncome"])
c = to_date(c, ["BirthDate", "DateFirstPurchase"])
c = c.merge(geo, on="GeographyKey", how="left")
age_ref = pd.Timestamp("2014-01-31")  # end of the sample's sales history
age = ((age_ref - pd.to_datetime(c.BirthDate)).dt.days // 365).astype("Int64")
dim_customer = pd.DataFrame({
    "customer_key": c.CustomerKey, "customer_code": c.CustomerAlternateKey,
    "customer_name": (c.FirstName.fillna("") + " " + c.LastName.fillna("")).str.strip(),
    "gender": c.Gender.map({"M": "Male", "F": "Female"}),
    "marital_status": c.MaritalStatus.map({"M": "Married", "S": "Single"}),
    "birth_date": c.BirthDate, "age": age,
    "age_band": pd.cut(age, [0, 34, 44, 54, 64, 200], labels=["<35", "35-44", "45-54", "55-64", "65+"]).astype(str),
    "yearly_income": c.YearlyIncome,
    "income_band": pd.cut(c.YearlyIncome, [-1, 30000, 60000, 90000, 130000, 10**9],
                          labels=["<30K", "30-60K", "60-90K", "90-130K", "130K+"]).astype(str),
    "education": c.EnglishEducation, "occupation": c.EnglishOccupation,
    "total_children": c.TotalChildren, "children_at_home": c.NumberChildrenAtHome,
    "is_home_owner": c.HouseOwnerFlag == 1, "cars_owned": c.NumberCarsOwned,
    "commute_distance": c.CommuteDistance, "date_first_purchase": c.DateFirstPurchase,
    "city": c.city, "state_province": c.state_province, "country": c.country, "postal_code": c.postal_code,
})
save(dim_customer, "dim_customer")

# dim_reseller
r = read_source("DimReseller")
r = to_num(r, ["ResellerKey", "GeographyKey", "NumberEmployees", "FirstOrderYear", "LastOrderYear", "YearOpened"],
           "int")
r = to_num(r, ["AnnualSales", "AnnualRevenue"])
r = r.merge(geo, on="GeographyKey", how="left")
dim_reseller = pd.DataFrame({
    "reseller_key": r.ResellerKey, "reseller_code": r.ResellerAlternateKey, "reseller_name": r.ResellerName,
    "business_type": r.BusinessType, "number_employees": r.NumberEmployees,
    "order_frequency": r.OrderFrequency.map({"A": "Annual", "S": "Semi-annual", "Q": "Quarterly"}),
    "product_line": r.ProductLine, "annual_sales": r.AnnualSales, "annual_revenue": r.AnnualRevenue,
    "year_opened": r.YearOpened, "first_order_year": r.FirstOrderYear, "last_order_year": r.LastOrderYear,
    "city": r.city, "state_province": r.state_province, "country": r.country,
})
save(dim_reseller, "dim_reseller")

# dim_sales_territory
t = to_num(read_source("DimSalesTerritory"), ["SalesTerritoryKey"], "int")
save(pd.DataFrame({"sales_territory_key": t.SalesTerritoryKey, "region": t.SalesTerritoryRegion,
                   "country": t.SalesTerritoryCountry, "territory_group": t.SalesTerritoryGroup}),
     "dim_sales_territory")

# dim_promotion
pr = to_num(read_source("DimPromotion"), ["PromotionKey", "MinQty", "MaxQty"], "int")
pr = to_date(to_num(pr, ["DiscountPct"]), ["StartDate", "EndDate"])
save(pd.DataFrame({"promotion_key": pr.PromotionKey, "promotion_name": pr.EnglishPromotionName,
                   "discount_pct": pr.DiscountPct, "promotion_type": pr.EnglishPromotionType,
                   "promotion_category": pr.EnglishPromotionCategory, "start_date": pr.StartDate,
                   "end_date": pr.EndDate, "min_qty": pr.MinQty, "max_qty": pr.MaxQty}), "dim_promotion")

# dim_employee (sales reps and their managers)
e = to_num(read_source("DimEmployee"), ["EmployeeKey", "ParentEmployeeKey", "SalesTerritoryKey",
                                        "SalesPersonFlag", "CurrentFlag"], "int")
e = to_date(e, ["HireDate"])
save(pd.DataFrame({"employee_key": e.EmployeeKey, "manager_employee_key": e.ParentEmployeeKey,
                   "employee_name": (e.FirstName.fillna("") + " " + e.LastName.fillna("")).str.strip(),
                   "title": e.Title, "department": e.DepartmentName, "sales_territory_key": e.SalesTerritoryKey,
                   "hire_date": e.HireDate, "is_sales_person": e.SalesPersonFlag == 1,
                   "is_current": e.CurrentFlag == 1, "status": e.Status}), "dim_employee")

# dim_currency
cu = to_num(read_source("DimCurrency"), ["CurrencyKey"], "int")
save(pd.DataFrame({"currency_key": cu.CurrencyKey, "currency_code": cu.CurrencyAlternateKey,
                   "currency_name": cu.CurrencyName}), "dim_currency")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Facts

# CELL ********************

MONEY = ["UnitPrice", "ExtendedAmount", "UnitPriceDiscountPct", "DiscountAmount", "ProductStandardCost",
         "TotalProductCost", "SalesAmount", "TaxAmt", "Freight"]


def sales_fact(name, extra_keys):
    f = read_source(name)
    f = to_num(f, ["ProductKey", "OrderDateKey", "DueDateKey", "ShipDateKey", "PromotionKey", "CurrencyKey",
                   "SalesTerritoryKey", "SalesOrderLineNumber", "OrderQuantity"] + list(extra_keys), "int")
    f = to_date(to_num(f, MONEY), ["OrderDate", "DueDate", "ShipDate"])
    out = pd.DataFrame({
        "sales_order_number": f.SalesOrderNumber, "sales_order_line": f.SalesOrderLineNumber,
        "order_date_key": f.OrderDateKey, "ship_date_key": f.ShipDateKey, "due_date_key": f.DueDateKey,
        "order_date": f.OrderDate, "ship_date": f.ShipDate, "due_date": f.DueDate,
        "product_key": f.ProductKey,
    })
    for src, dst in extra_keys.items():
        out[dst] = f[src]
    out = out.assign(
        promotion_key=f.PromotionKey, currency_key=f.CurrencyKey, sales_territory_key=f.SalesTerritoryKey,
        order_quantity=f.OrderQuantity, unit_price=f.UnitPrice, discount_amount=f.DiscountAmount,
        sales_amount=f.SalesAmount, total_product_cost=f.TotalProductCost,
        gross_margin=(f.SalesAmount - f.TotalProductCost).round(4), tax_amount=f.TaxAmt, freight=f.Freight,
    )
    return out


save(sales_fact("FactInternetSales", {"CustomerKey": "customer_key"}), "fact_internet_sales")
save(sales_fact("FactResellerSales", {"ResellerKey": "reseller_key", "EmployeeKey": "employee_key"}),
     "fact_reseller_sales")

inv = to_num(read_source("FactProductInventory"), ["ProductKey", "DateKey", "UnitsIn", "UnitsOut",
                                                   "UnitsBalance"], "int")
inv = to_date(to_num(inv, ["UnitCost"]), ["MovementDate"])
# The source carries balances forward with no movements after sales end; keep only the active history.
last_active = inv.loc[(inv.UnitsIn > 0) | (inv.UnitsOut > 0), "MovementDate"].max()
inv = inv[inv.MovementDate <= last_active]
print(f"  inventory history trimmed to last activity date {last_active}")
save(pd.DataFrame({"product_key": inv.ProductKey, "date_key": inv.DateKey, "movement_date": inv.MovementDate,
                   "unit_cost": inv.UnitCost, "units_in": inv.UnitsIn, "units_out": inv.UnitsOut,
                   "units_balance": inv.UnitsBalance,
                   "inventory_value": (inv.UnitsBalance * inv.UnitCost).round(2)}), "fact_product_inventory")

q = to_num(read_source("FactSalesQuota"), ["EmployeeKey", "DateKey", "CalendarYear", "CalendarQuarter"], "int")
q = to_date(to_num(q, ["SalesAmountQuota"]), ["Date"])
save(pd.DataFrame({"employee_key": q.EmployeeKey, "date_key": q.DateKey, "quota_date": q.Date,
                   "calendar_year": q.CalendarYear, "calendar_quarter": q.CalendarQuarter,
                   "sales_amount_quota": q.SalesAmountQuota}), "fact_sales_quota")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# MARKDOWN ********************

# ## Aggregate: inventory status (latest snapshot + days of supply), one row per SKU
# 
# AdventureWorks keeps several `product_key` versions per SKU (price history) and each version carries its own
# stock rows, so stock is rolled up to `product_code` (SKU) with attributes from the current product version.
# 
# * `units_on_hand` = balance on the latest movement date (all versions of the SKU)
# * `avg_daily_units_out_90d` = average daily outbound units over the 90 days before the latest snapshot
# * `days_of_supply` = units_on_hand / avg_daily_units_out_90d
# * `stock_status` = `Out of stock` / `Below reorder point` / `Below safety stock` / `Healthy`

# CELL ********************

spark.sql("""
CREATE OR REPLACE TABLE agg_inventory_status AS
WITH latest AS (SELECT MAX(movement_date) AS snapshot_date FROM fact_product_inventory),
sku AS (
  SELECT product_key, product_code, product_name, category, subcategory, safety_stock_level, reorder_point,
         ROW_NUMBER() OVER (PARTITION BY product_code
                            ORDER BY CASE WHEN status = 'Current' THEN 0 ELSE 1 END, product_key DESC) AS rn
  FROM dim_product
),
cur AS (
  SELECT p.product_code, l.snapshot_date, SUM(i.units_balance) AS units_on_hand,
         SUM(i.inventory_value) AS inventory_value
  FROM fact_product_inventory i
  JOIN latest l ON i.movement_date = l.snapshot_date
  JOIN dim_product p ON i.product_key = p.product_key
  GROUP BY p.product_code, l.snapshot_date
),
demand AS (
  SELECT p.product_code, SUM(i.units_out) / 90.0 AS avg_daily_units_out_90d
  FROM fact_product_inventory i
  JOIN latest l ON i.movement_date > date_sub(l.snapshot_date, 90) AND i.movement_date <= l.snapshot_date
  JOIN dim_product p ON i.product_key = p.product_key
  GROUP BY p.product_code
)
SELECT cur.snapshot_date, s.product_code, s.product_name, s.category, s.subcategory,
       cur.units_on_hand, s.safety_stock_level, s.reorder_point,
       ROUND(cur.inventory_value / NULLIF(cur.units_on_hand, 0), 4) AS unit_cost,
       ROUND(cur.inventory_value, 2) AS inventory_value,
       ROUND(d.avg_daily_units_out_90d, 3) AS avg_daily_units_out_90d,
       CASE WHEN d.avg_daily_units_out_90d > 0 THEN ROUND(cur.units_on_hand / d.avg_daily_units_out_90d, 1) END
         AS days_of_supply,
       CASE WHEN cur.units_on_hand <= 0 THEN 'Out of stock'
            WHEN cur.units_on_hand < s.reorder_point THEN 'Below reorder point'
            WHEN cur.units_on_hand < s.safety_stock_level THEN 'Below safety stock'
            ELSE 'Healthy' END AS stock_status
FROM cur
JOIN sku s ON cur.product_code = s.product_code AND s.rn = 1
LEFT JOIN demand d ON cur.product_code = d.product_code
""")
display(spark.sql("SELECT stock_status, COUNT(*) skus, SUM(inventory_value) value FROM agg_inventory_status GROUP BY 1"))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Validation summary
for t in ["dim_date", "dim_product", "dim_customer", "dim_reseller", "dim_sales_territory", "dim_promotion",
          "dim_employee", "dim_currency", "fact_internet_sales", "fact_reseller_sales", "fact_product_inventory",
          "fact_sales_quota", "agg_inventory_status"]:
    print(f"{t:28s} {spark.table(t).count():>10,}")

print(spark.sql("""SELECT MIN(order_date) first_order, MAX(order_date) last_order,
                   ROUND(SUM(sales_amount), 2) internet_sales FROM fact_internet_sales""").collect())
print(spark.sql("""SELECT MIN(movement_date), MAX(movement_date) FROM fact_product_inventory""").collect())

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
