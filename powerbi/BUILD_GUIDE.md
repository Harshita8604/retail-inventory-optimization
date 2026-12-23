# Build the Power BI dashboard

The CSV files in `outputs/` are ready to load. These steps have not been tested in
Power BI Desktop, so check each total against `outputs/summary.json`.

1. **Load.** Get data > Text/CSV: `dim_product`, `fact_weekly_sales`, `inventory_plan`,
   `monthly_sales`, `forecast_accuracy`, `possible_stockouts`.
   In Power Query set every `stock_code` column to **Text** and `week` to **Date**.
2. **Date table.** Modeling > New table, then mark it as a date table:
   `dim_date = ADDCOLUMNS(CALENDAR(DATE(2009,12,1), DATE(2011,12,31)), "Year", YEAR([Date]), "Month", FORMAT([Date], "yyyy-MM"))`
3. **Relationships.**
   - `dim_product[stock_code]` 1 to many `fact_weekly_sales[stock_code]`
   - `dim_product[stock_code]` 1 to many `possible_stockouts[stock_code]`
   - `dim_product[stock_code]` 1 to 1 `inventory_plan[stock_code]`
   - `dim_date[Date]` 1 to many `fact_weekly_sales[week]`
4. **Measures.** Copy them from `measures.dax`.
5. **Pages.**

| Page | Question | Visuals |
|---|---|---|
| Sales | What earns the money? | Cards: Revenue, Revenue YoY %, Return Rate. Line: Revenue by month. Bar: top 10 products. Slicer: ABC class |
| Reorder | What do we order now? | Cards: Products To Reorder, Stockout Risk Products. Table: product, forecast, reorder point, stock, order quantity. Slicer: status |
| Leakage | Where is revenue lost? | Card: Possible Lost Revenue. Table: possible stockouts. Bar: products by returned value |
| Forecast | Can we trust it? | Bar: WAPE by method where stage = test |

Add the text "Stock levels are simulated" to the Reorder page.

`fact_weekly_sales` covers full weeks only, so its revenue is slightly below `dim_product`.
