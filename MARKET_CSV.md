# Market CSV

Choose one society per file. Export UTF-8 CSV with a header and one row for each order, including identical listings. The limits are 8 MiB and 50,000 rows. Market data is visible to all signed-in members. Omit personal information.

~~~csv
Category,Item,Market,Side,Price,Quantity,Society,CapturedAt
Food,Bread,Local,Buy,2.50,10,Oak,2026-12-29T16:00:00Z
Food,Bread,Local,Sell,3,4,Oak,2026-12-29T16:00:00Z
Food,Bread,Global,Sell,4,20,Oak,2026-12-29T16:00:00Z
~~~

Category, Item, Market (Local or Global), Side (Buy or Sell) and Price (positive unit price with a decimal point when needed) are required. Quantity is an optional positive whole number. If included, Society must match the selected destination. CapturedAt accepts an ISO 8601 timestamp with a time zone and defaults to the import time. Use the same timestamp for all orders in each capture, including rows collected by scrolling. Avoid thousands separators.

The latest snapshot is selected independently per society, market, category, item and side. Include the complete list of orders for each side you scan. Another submission with the same capture time replaces that side's visible snapshot. Unscanned products or sides retain their previous prices and timestamps. An identical file is ignored. Orders shows the most recent and previous snapshots. An empty order book cannot be inferred from a missing row.
