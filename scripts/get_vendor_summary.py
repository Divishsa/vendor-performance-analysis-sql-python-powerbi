import sqlite3
import pandas as pd
import logging
import os
from ingestion_db import ingest_db

# Make sure logs folder exists
os.makedirs("logs", exist_ok=True)

# Reset root handlers (important if running in notebooks/IDEs)
for handler in logging.root.handlers[:]:
    logging.root.removeHandler(handler)

# Configure logging to both console and file
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("logs/get_vendor_summary.log", mode="w"),
        logging.StreamHandler()
    ]
)


def create_vendor_summary(conn):
    """
    Merge tables (purchases, purchase_prices, sales, vendor_invoice)
    to get overall vendor summary
    """
    vendor_sales_summary = pd.read_sql_query("""
        WITH FreightSummary AS (
            SELECT
                VendorNumber,
                SUM(Freight) AS FreightCost
            FROM vendor_invoice
            GROUP BY VendorNumber
        ),
        PurchaseSummary AS (
            SELECT 
                p.VendorNumber,
                p.VendorName,
                p.Brand,
                p.Description,
                p.PurchasePrice,
                pp.Price AS ActualPrice,
                pp.Volume,
                SUM(p.Quantity) AS TotalPurchaseQuantity,
                SUM(p.Dollars) AS TotalPurchaseDollars
            FROM purchases p
            JOIN purchase_prices pp
                ON p.Brand = pp.Brand
            WHERE p.PurchasePrice > 0
            GROUP BY p.VendorNumber, p.VendorName, p.Brand, 
                     p.Description, p.PurchasePrice, pp.Price, pp.Volume
        ),
        SalesSummary AS (
            SELECT
                VendorNo,
                Brand,
                SUM(SalesQuantity) AS TotalSalesQuantity,
                SUM(SalesDollars) AS TotalSalesDollars,
                SUM(SalesPrice) AS TotalSalesPrice,
                SUM(ExciseTax) AS TotalExciseTax
            FROM sales
            GROUP BY VendorNo, Brand
        )
        SELECT
            ps.VendorNumber,
            ps.VendorName,
            ps.Brand,
            ps.Description,
            ps.PurchasePrice,
            ps.ActualPrice,
            ps.Volume,
            ps.TotalPurchaseQuantity,
            ps.TotalPurchaseDollars,
            ss.TotalSalesQuantity,
            ss.TotalSalesDollars,
            ss.TotalSalesPrice,
            ss.TotalExciseTax,
            fs.FreightCost
        FROM PurchaseSummary ps
        LEFT JOIN SalesSummary ss
            ON ps.VendorNumber = ss.VendorNo
            AND ps.Brand = ss.Brand
        LEFT JOIN FreightSummary fs
            ON ps.VendorNumber = fs.VendorNumber
        ORDER BY ps.TotalPurchaseDollars DESC
    """, conn)
    return vendor_sales_summary


def clean_data(df):
    """Clean and enrich vendor summary dataframe"""
    # Ensure numeric type
    df['Volume'] = df['Volume'].astype(float)

    # Fill missing values
    df.fillna(0, inplace=True)

    # Remove trailing spaces
    df['VendorName'] = df['VendorName'].str.strip()
    df['Description'] = df['Description'].str.strip()

    # New calculated columns
    df['GrossProfit'] = df['TotalSalesDollars'] - df['TotalPurchaseDollars']
    df['ProfitMargin'] = (
        (df['GrossProfit'] / df['TotalSalesDollars']) * 100
    ).replace([float("inf"), -float("inf")], 0)
    df['StockTurnOver'] = (
        df['TotalSalesQuantity'] / df['TotalPurchaseQuantity']
    ).replace([float("inf"), -float("inf")], 0)
    df['SalesToPurchaseRatio'] = (
        df['TotalSalesDollars'] / df['TotalPurchaseDollars']
    ).replace([float("inf"), -float("inf")], 0)

    return df


if __name__ == '__main__':
    # Create DB connection
    conn = sqlite3.connect('inventory.db')

    logging.info("Creating Vendor Summary Table....")
    summary_df = create_vendor_summary(conn)
    logging.info("\n%s", summary_df.head())

    logging.info("Cleaning Data.....")
    clean_df = clean_data(summary_df)
    logging.info("\n%s", clean_df.head())

    logging.info("Ingesting data....")
    ingest_db(clean_df, 'vendor_sales_summary', conn)

    logging.info("Completed successfully!")

