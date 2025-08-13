# app.py
import streamlit as st
import sqlite3
from sqlite3 import Connection
import pandas as pd
from datetime import datetime
import io
import base64

DB_PATH = "billing.db"

# -------------------------
# Database helpers
# -------------------------
def get_connection() -> Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    return conn

def init_db():
    conn = get_connection()
    c = conn.cursor()
    # products table
    c.execute('''
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE,
            unit_price REAL,
            gst_percent REAL
        )
    ''')
    # invoices table
    c.execute('''
        CREATE TABLE IF NOT EXISTS invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_no TEXT UNIQUE,
            customer_name TEXT,
            date TEXT,
            subtotal REAL,
            total_gst REAL,
            total_amount REAL
        )
    ''')
    # invoice items
    c.execute('''
        CREATE TABLE IF NOT EXISTS invoice_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_id INTEGER,
            product_name TEXT,
            qty INTEGER,
            unit_price REAL,
            gst_percent REAL,
            gst_amount REAL,
            line_total REAL,
            FOREIGN KEY (invoice_id) REFERENCES invoices(id)
        )
    ''')
    conn.commit()
    conn.close()

def add_product(name: str, unit_price: float, gst_percent: float):
    conn = get_connection()
    c = conn.cursor()
    try:
        c.execute('INSERT INTO products (name, unit_price, gst_percent) VALUES (?, ?, ?)', (name, unit_price, gst_percent))
        conn.commit()
        return True, "Product added."
    except sqlite3.IntegrityError:
        return False, "Product with this name already exists."
    finally:
        conn.close()

def update_product(name: str, unit_price: float, gst_percent: float):
    conn = get_connection()
    c = conn.cursor()
    c.execute('UPDATE products SET unit_price = ?, gst_percent = ? WHERE name = ?', (unit_price, gst_percent, name))
    conn.commit()
    conn.close()

def get_all_products():
    conn = get_connection()
    df = pd.read_sql_query('SELECT * FROM products ORDER BY name', conn)
    conn.close()
    return df

def get_product_by_name(name: str):
    conn = get_connection()
    c = conn.cursor()
    c.execute('SELECT * FROM products WHERE name = ?', (name,))
    row = c.fetchone()
    conn.close()
    return row

def create_invoice_record(bill_no, customer_name, date, subtotal, total_gst, total_amount):
    conn = get_connection()
    c = conn.cursor()
    c.execute('INSERT INTO invoices (bill_no, customer_name, date, subtotal, total_gst, total_amount) VALUES (?, ?, ?, ?, ?, ?)',
              (bill_no, customer_name, date, subtotal, total_gst, total_amount))
    invoice_id = c.lastrowid
    conn.commit()
    conn.close()
    return invoice_id

def create_invoice_item(invoice_id, product_name, qty, unit_price, gst_percent, gst_amount, line_total):
    conn = get_connection()
    c = conn.cursor()
    c.execute('INSERT INTO invoice_items (invoice_id, product_name, qty, unit_price, gst_percent, gst_amount, line_total) VALUES (?, ?, ?, ?, ?, ?, ?)',
              (invoice_id, product_name, qty, unit_price, gst_percent, gst_amount, line_total))
    conn.commit()
    conn.close()

def find_invoices_by_bill_or_customer(term: str):
    conn = get_connection()
    df = pd.read_sql_query("SELECT * FROM invoices WHERE bill_no LIKE ? OR customer_name LIKE ? ORDER BY id DESC",
                           conn, params=(f"%{term}%", f"%{term}%"))
    conn.close()
    return df

def get_invoice_details(invoice_id: int):
    conn = get_connection()
    inv = pd.read_sql_query('SELECT * FROM invoices WHERE id = ?', conn, params=(invoice_id,))
    items = pd.read_sql_query('SELECT * FROM invoice_items WHERE invoice_id = ?', conn, params=(invoice_id,))
    conn.close()
    return inv, items

# -------------------------
# Utilities
# -------------------------
def generate_bill_no():
    # Format: BILL-YYYYMMDD-HHMMSS-<randomsuffix>
    now = datetime.now()
    return f"BILL-{now.strftime('%Y%m%d')}-{now.strftime('%H%M%S')}"

def to_currency(x):
    return f"₹ {x:,.2f}"

def invoice_to_html(invoice_row: pd.Series, items_df: pd.DataFrame):
    header = f"""
    <html>
    <head>
    <meta charset="utf-8" />
    <style>
      body {{ font-family: Arial, sans-serif; margin: 20px; }}
      .invoice-box {{ border: 1px solid #eee; padding: 20px; max-width: 800px; }}
      table {{ width: 100%; border-collapse: collapse; }}
      th, td {{ padding: 8px; border-bottom: 1px solid #ddd; text-align: left; }}
      th {{ background: #f7f7f7; }}
      .right {{ text-align: right; }}
    </style>
    </head>
    <body>
      <div class="invoice-box">
        <h2>Invoice</h2>
        <p><strong>Bill No:</strong> {invoice_row['bill_no']}<br/>
        <strong>Date:</strong> {invoice_row['date']}<br/>
        <strong>Customer:</strong> {invoice_row['customer_name']}</p>
        <table>
          <thead>
            <tr>
              <th>#</th><th>Product</th><th>Qty</th><th>Unit Price</th><th>GST%</th><th class="right">GST Amt</th><th class="right">Line Total</th>
            </tr>
          </thead>
          <tbody>
    """
    rows = ""
    for i, r in items_df.iterrows():
        rows += f"<tr><td>{i+1}</td><td>{r['product_name']}</td><td>{r['qty']}</td><td class='right'>{to_currency(r['unit_price'])}</td><td class='right'>{r['gst_percent']}%</td><td class='right'>{to_currency(r['gst_amount'])}</td><td class='right'>{to_currency(r['line_total'])}</td></tr>"
    footer = f"""
          </tbody>
        </table>
        <br/>
        <table>
          <tr><td><strong>Subtotal:</strong></td><td class="right">{to_currency(invoice_row['subtotal'])}</td></tr>
          <tr><td><strong>Total GST:</strong></td><td class="right">{to_currency(invoice_row['total_gst'])}</td></tr>
          <tr><td><strong><h3>Total:</h3></strong></td><td class="right"><h3>{to_currency(invoice_row['total_amount'])}</h3></td></tr>
        </table>
      </div>
    </body>
    </html>
    """
    return header + rows + footer

def df_to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode('utf-8')

def html_to_download_bytes(html: str) -> bytes:
    return html.encode('utf-8')

# -------------------------
# Streamlit UI
# -------------------------
st.set_page_config(page_title="Billing System", layout="wide")
st.title("🧾 INDIA ELECTRONIC MART")

init_db()

# Sidebar product management
st.sidebar.header("Product Management")
with st.sidebar.form("add_product_form", clear_on_submit=True):
    p_name = st.text_input("Product name", key="p_name")
    p_price = st.number_input("Unit price (₹)", min_value=0.0, format="%.2f", key="p_price")
    p_gst = st.number_input("GST percent", min_value=0.0, format="%.2f", key="p_gst")
    submitted = st.form_submit_button("Add / Update Product")
    if submitted:
        if p_name.strip() == "":
            st.sidebar.warning("Enter product name.")
        else:
            existing = get_product_by_name(p_name.strip())
            if existing:
                update_product(p_name.strip(), float(p_price), float(p_gst))
                st.sidebar.success("Product updated.")
            else:
                ok, msg = add_product(p_name.strip(), float(p_price), float(p_gst))
                if ok:
                    st.sidebar.success(msg)
                else:
                    st.sidebar.error(msg)

st.sidebar.markdown("---")
if st.sidebar.button("Show All Products"):
    dfp = get_all_products()
    st.sidebar.dataframe(dfp)

# Initialize cart in session state
if "cart" not in st.session_state:
    st.session_state.cart = []  # list of dicts: product_name, qty, unit_price, gst_percent, gst_amount, line_total

# Main - New Bill
st.header("Create New Bill")
col1, col2 = st.columns([2,1])
with col1:
    customer_name = st.text_input("Customer name", value="", key="customer_name")
with col2:
    bill_no = st.text_input("Bill number", value=generate_bill_no(), disabled=True)

products_df = get_all_products()
product_list = products_df['name'].tolist() if not products_df.empty else []

st.subheader("Add Item to Cart")
c1, c2, c3, c4 = st.columns([3,1,1,1])
with c1:
    selected_product = st.selectbox("Select product (or type new)", options=["-- New product --"] + product_list, key="selected_product")
    custom_name = None
    if selected_product == "-- New product --":
        custom_name = st.text_input("Product name (new)", key="custom_name")
with c2:
    qty = st.number_input("Qty", min_value=1, value=1, step=1, key="qty")
with c3:
    unit_price_input = st.number_input("Unit price (₹)", min_value=0.0, format="%.2f", key="unit_price_input")
with c4:
    gst_input = st.number_input("GST %", min_value=0.0, format="%.2f", key="gst_input")

# Auto-fill unit price and gst when selecting existing product
if selected_product != "-- New product --" and selected_product:
    row = get_product_by_name(selected_product)
    if row:
        default_unit_price = float(row[2])
        default_gst = float(row[3])
    else:
        default_unit_price = 0.0
        default_gst = 0.0
else:
    default_unit_price = 0.0
    default_gst = 0.0

add_item_col, clear_col = st.columns([1,1])
with add_item_col:
    if st.button("➕ Add Item to Cart"):
        name = custom_name.strip() if custom_name else selected_product
        if not name or name.strip() == "":
            st.warning("Enter a product name.")
        else:
            unit_price = float(st.session_state.unit_price_input)
            gst_percent = float(st.session_state.gst_input)
            line_total_without_gst = qty * unit_price
            gst_amount = line_total_without_gst * gst_percent / 100.0
            line_total = line_total_without_gst + gst_amount
            st.session_state.cart.append({
                "product_name": name,
                "qty": int(qty),
                "unit_price": float(unit_price),
                "gst_percent": float(gst_percent),
                "gst_amount": float(gst_amount),
                "line_total": float(line_total)
            })
            st.success(f"Added {name} x {qty} to cart.")
            # If new product and user entered details, optionally save product
            if custom_name:
                try:
                    add_product(name, unit_price, gst_percent)
                except Exception:
                    pass

with clear_col:
    if st.button("🧹 Clear Cart"):
        st.session_state.cart = []
        st.experimental_rerun()

# Show cart
st.subheader("Cart")
if len(st.session_state.cart) == 0:
    st.info("Cart is empty. Add items above.")
else:
    cart_df = pd.DataFrame(st.session_state.cart)
    # Show nicely
    cart_df_display = cart_df.copy()
    cart_df_display['unit_price'] = cart_df_display['unit_price'].apply(to_currency)
    cart_df_display['gst_amount'] = cart_df_display['gst_amount'].apply(to_currency)
    cart_df_display['line_total'] = cart_df_display['line_total'].apply(to_currency)
    st.dataframe(cart_df_display, use_container_width=True)

# Totals
subtotal = sum(item['unit_price'] * item['qty'] for item in st.session_state.cart)
total_gst = sum(item['gst_amount'] for item in st.session_state.cart)
total_amount = subtotal + total_gst

colA, colB, colC = st.columns(3)
with colA:
    st.metric("Subtotal", to_currency(subtotal))
with colB:
    st.metric("Total GST", to_currency(total_gst))
with colC:
    st.metric("Grand Total", to_currency(total_amount))

# Generate and Save Bill
st.subheader("Finalize & Save Invoice")
if st.button("✅ Generate & Save Invoice"):
    if len(st.session_state.cart) == 0:
        st.warning("Cart is empty.")
    elif customer_name.strip() == "":
        st.warning("Enter customer name.")
    else:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        bill = bill_no
        invoice_id = create_invoice_record(bill, customer_name.strip(), now_str, float(subtotal), float(total_gst), float(total_amount))
        # Save items
        for item in st.session_state.cart:
            create_invoice_item(invoice_id,
                                item['product_name'],
                                item['qty'],
                                item['unit_price'],
                                item['gst_percent'],
                                item['gst_amount'],
                                item['line_total'])
        st.success(f"Invoice saved as {bill} (id={invoice_id})")
        # Prepare downloadable CSV of items and an HTML invoice
        inv_row_df, inv_items_df = get_invoice_details(invoice_id)
        inv_row = inv_row_df.iloc[0]
        # Download items CSV
        csv_bytes = df_to_csv_bytes(inv_items_df)
        st.download_button("Download items CSV", data=csv_bytes, file_name=f"{bill}_items.csv", mime="text/csv")
        # Download invoice HTML
        inv_html = invoice_to_html(inv_row, inv_items_df)
        st.download_button("Download invoice (HTML)", data=html_to_download_bytes(inv_html),
                           file_name=f"{bill}.html", mime="text/html")
        # Clear cart for next invoice
        st.session_state.cart = []
        st.experimental_rerun()

# Search invoices
st.header("Search / View Invoices")
search_term = st.text_input("Search by bill number or customer name", key="search_term")
if st.button("Search"):
    if search_term.strip() == "":
        st.info("Enter a search term.")
    else:
        df_search = find_invoices_by_bill_or_customer(search_term.strip())
        if df_search.empty:
            st.warning("No invoices found.")
        else:
            st.dataframe(df_search, use_container_width=True)
            # Let user pick an invoice to view details
            sel = st.selectbox("Select invoice id to view details", options=df_search['id'].tolist())
            inv_row_df, inv_items_df = get_invoice_details(int(sel))
            inv_row = inv_row_df.iloc[0]
            st.markdown(f"**Bill No:** {inv_row['bill_no']}  \n**Customer:** {inv_row['customer_name']}  \n**Date:** {inv_row['date']}")
            st.dataframe(inv_items_df, use_container_width=True)
            st.write("Subtotal:", to_currency(inv_row['subtotal']))
            st.write("Total GST:", to_currency(inv_row['total_gst']))
            st.write("Total Amount:", to_currency(inv_row['total_amount']))
            # Download options
            st.download_button("Download Invoice (HTML)", data=html_to_download_bytes(invoice_to_html(inv_row, inv_items_df)),
                               file_name=f"{inv_row['bill_no']}.html", mime="text/html")
            st.download_button("Download Items CSV", data=df_to_csv_bytes(inv_items_df),
                               file_name=f"{inv_row['bill_no']}_items.csv", mime="text/csv")

st.markdown("---")
st.caption("This app uses a local SQLite file `billing.db`. On Streamlit Cloud, this file will persist per deployment (use an external DB if you need multi-user persistent storage across deployments).")
