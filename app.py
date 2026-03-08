import streamlit as st
import pandas as pd
from fpdf import FPDF
import sqlite3
from datetime import date, datetime
import os

os.makedirs("Angebote", exist_ok=True)
os.makedirs("Rechnungen", exist_ok=True)
os.makedirs("E_Rechnungen", exist_ok=True)
import zipfile
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders

st.set_page_config(page_title="InnenPro DE", layout="wide")
st.title("🛠️ InnenPro DE - Dein Handwerks-Manager")

# Папка для фото задач
os.makedirs("aufgaben_fotos", exist_ok=True)


# База данных
@st.cache_resource
def get_connection():
    return sqlite3.connect("bau_kalk.db", check_same_thread=False)


conn = get_connection()
c = conn.cursor()

# === ТАБЛИЦЫ ===
c.execute(
    """CREATE TABLE IF NOT EXISTS kunden (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    strasse TEXT,
    plz TEXT,
    ort TEXT,
    telefon TEXT,
    email TEXT,
    ust_id TEXT
)"""
)

c.execute(
    """CREATE TABLE IF NOT EXISTS projekte (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kunde_id INTEGER,
    titel TEXT NOT NULL,
    adresse TEXT,
    start_datum TEXT,
    status TEXT DEFAULT 'In Planung',
    FOREIGN KEY (kunde_id) REFERENCES kunden(id)
)"""
)

c.execute(
    """CREATE TABLE IF NOT EXISTS positionen (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    projekt_id INTEGER,
    pos TEXT,
    beschreibung TEXT,
    menge REAL,
    einheit TEXT,
    preis REAL,
    mwst REAL,
    art TEXT,
    FOREIGN KEY (projekt_id) REFERENCES projekte(id)
)"""
)

c.execute(
    """CREATE TABLE IF NOT EXISTS aufgaben (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    projekt_id INTEGER,
    titel TEXT NOT NULL,
    beschreibung TEXT,
    verantwortlich TEXT,
    faellig TEXT,
    status TEXT DEFAULT 'Offen',
    prioritaet TEXT DEFAULT 'Mittel',
    foto TEXT,
    erstellt TEXT DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (projekt_id) REFERENCES projekte(id)
)"""
)

c.execute(
    """CREATE TABLE IF NOT EXISTS firma (
    id INTEGER PRIMARY KEY,
    firmenname TEXT,
    strasse TEXT,
    plz TEXT,
    ort TEXT,
    telefon TEXT,
    email TEXT,
    ust_id TEXT,
    steuernummer TEXT,
    iban TEXT,
    bic TEXT,
    zahlungsbedingungen TEXT DEFAULT 'Zahlbar innerhalb 14 Tagen netto'
)"""
)

c.execute(
    """CREATE TABLE IF NOT EXISTS dokumente_nummern (
    jahr INTEGER,
    typ TEXT,           -- "AN" или "RE"
    letzte_nummer INTEGER DEFAULT 0,
    PRIMARY KEY (jahr, typ)
)"""
)

c.execute(
    """CREATE TABLE IF NOT EXISTS rechnungen (
    id INTEGER PRIMARY KEY,
    nummer TEXT UNIQUE,
    datum TEXT,
    projekt_id INTEGER,
    brutto REAL DEFAULT 0,
    status TEXT DEFAULT 'Entwurf'
)"""
)

c.execute(
    """
CREATE TABLE IF NOT EXISTS zeiterfassung (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mitarbeiter_id INTEGER,
    projekt_id INTEGER,
    datum TEXT,
    stunden REAL,
    beschreibung TEXT
)
"""
)

c.execute("INSERT OR IGNORE INTO firma (id) VALUES (1)")
conn.commit()

# === ФУНКЦИЯ НУМЕРАЦИИ (вставь сюда) ===


def get_next_document_number(typ):
    jahr = date.today().year

    c.execute(
        "SELECT letzte_nummer FROM dokumente_nummern WHERE jahr=? AND typ=?",
        (jahr, typ),
    )

    row = c.fetchone()

    if row is None:
        nummer = 1
        c.execute(
            "INSERT INTO dokumente_nummern (jahr, typ, letzte_nummer) VALUES (?, ?, 1)",
            (jahr, typ),
        )
    else:
        nummer = row[0] + 1
        c.execute(
            "UPDATE dokumente_nummern SET letzte_nummer=? WHERE jahr=? AND typ=?",
            (nummer, jahr, typ),
        )

    conn.commit()

    return f"{typ}-{jahr}-{nummer:03d}"


def get_next_document_number(typ):
    jahr = date.today().year
    c.execute(
        "SELECT letzte_nummer FROM dokumente_nummern WHERE jahr=? AND typ=?",
        (jahr, typ),
    )
    row = c.fetchone()
    if row is None:
        nummer = 1
        c.execute(
            "INSERT INTO dokumente_nummern (jahr, typ, letzte_nummer) VALUES (?, ?, 1)",
            (jahr, typ),
        )
    else:
        nummer = row[0] + 1
        c.execute(
            "UPDATE dokumente_nummern SET letzte_nummer=? WHERE jahr=? AND typ=?",
            (nummer, jahr, typ),
        )
    conn.commit()
    return f"{typ}-{jahr}-{nummer:03d}"


# === ФУНКЦИИ (Angebot, Rechnung, ZUGFeRD) ===


def generate_angebot(
    proj_id,
    firma,
    conn,
):
    # Проверка данных
    proj_df = pd.read_sql(f"SELECT * FROM projekte WHERE id = {proj_id}", conn)
    if proj_df.empty:
        st.error("Проект не найден!")
        return
    proj = proj_df.iloc[0].to_dict()

    kunde_df = pd.read_sql(f"SELECT * FROM kunden WHERE id = {proj['kunde_id']}", conn)
    if kunde_df.empty:
        st.error("Клиент не найден! Выбери клиента в проекте.")
        return
    kunde = kunde_df.iloc[0].to_dict()

    nummer = get_next_document_number("AN")

    pdf = FPDF()
    pdf.add_page()
    pdf.image("logo.png", x=10, y=8, w=35)  # размер логотипа
    pdf.ln(38)  # отступ вниз после логотипа
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.set_font("Arial", "", 10)

    # --- Header Firma ---
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, firma["firmenname"], ln=True)

    pdf.set_font("Arial", "", 10)
    pdf.cell(0, 5, f"{firma['strasse']}", ln=True)
    pdf.cell(0, 5, f"{firma['plz']} {firma['ort']}", ln=True)
    pdf.cell(0, 5, f"Tel: {firma['telefon']}", ln=True)
    pdf.cell(0, 5, f"Email: {firma['email']}", ln=True)

    pdf.ln(10)

    # === ZUGFeRD ШТАМП (красный диагональный) ===
    pdf.set_text_color(220, 20, 60)  # красный цвет
    pdf.set_font("Arial", "B", 42)
    pdf.rotate(35)  # поворот 35°
    pdf.text(95, 145, "ZUGFeRD")  # положение штампа
    pdf.rotate(0)  # сброс поворота
    pdf.set_text_color(0, 0, 0)  # возвращаем чёрный цвет

    # --- Kunde ---
    pdf.set_font("Arial", "B", 11)
    pdf.cell(0, 6, "Kunde:", ln=True)

    pdf.set_font("Arial", "", 10)
    pdf.cell(0, 5, kunde["name"], ln=True)
    pdf.cell(0, 5, f"{kunde['strasse']}", ln=True)
    pdf.cell(0, 5, f"{kunde['plz']} {kunde['ort']}", ln=True)

    pdf.ln(10)

    # --- Titel ---
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 10, "ANGEBOT", ln=True)

    pdf.set_font("Arial", "", 10)
    pdf.cell(0, 6, f"Datum: {date.today()}", ln=True)
    pdf.cell(0, 6, f"Projekt: {proj['titel']}", ln=True)

    pdf.ln(10)

    # --- Tabelle Header ---
    pdf.set_font("Arial", "B", 10)

    pdf.cell(15, 8, "Pos", 1)
    pdf.cell(80, 8, "Beschreibung", 1)
    pdf.cell(20, 8, "Menge", 1)
    pdf.cell(20, 8, "EH", 1)
    pdf.cell(25, 8, "Preis", 1)
    pdf.cell(25, 8, "Gesamt", 1)
    pdf.ln()

    # --- Positionen ---
    df_pos = pd.read_sql(
        "SELECT * FROM positionen WHERE projekt_id = ?", conn, params=(proj_id,)
    )

    pdf.set_font("Arial", "", 10)

    netto = 0
    mwst19 = 0
    mwst7 = 0

    for _, row in df_pos.iterrows():

        beschreibung = str(row.get("beschreibung", ""))[:55]

        menge = float(row.get("menge") or 0)
        preis = float(row.get("preis") or 0)

        mwst = float(row.get("mwst") or 19)

        gesamt = menge * preis
        netto += gesamt

        if mwst == 19:
            mwst19 += gesamt * 0.19
        elif mwst == 7:
            mwst7 += gesamt * 0.07

        pdf.cell(15, 8, str(row.get("pos", "")), 1)
        pdf.cell(80, 8, beschreibung, 1)
        pdf.cell(20, 8, f"{menge:.2f}", 1, align="R")
        pdf.cell(20, 8, str(row.get("einheit", "")), 1)
        pdf.cell(25, 8, f"{preis:.2f} EUR", 1, align="R")
        pdf.cell(25, 8, f"{gesamt:.2f} EUR", 1, align="R")
        pdf.ln()

    brutto = netto + mwst19 + mwst7

    pdf.ln(5)

    # --- Summen ---
    pdf.cell(130)
    pdf.cell(40, 8, "Netto", 1)
    pdf.cell(25, 8, f"{netto:.2f} EUR", 1, align="R")
    pdf.ln()

    pdf.cell(130)
    pdf.cell(40, 8, "MwSt 19%", 1)
    pdf.cell(25, 8, f"{mwst19:.2f} EUR", 1, align="R")
    pdf.ln()

    pdf.cell(130)
    pdf.cell(40, 8, "MwSt 7%", 1)
    pdf.cell(25, 8, f"{mwst7:.2f} EUR", 1, align="R")
    pdf.ln()

    pdf.set_font("Arial", "B", 11)

    pdf.cell(130)
    pdf.cell(40, 8, "Gesamt", 1)
    pdf.cell(25, 8, f"{brutto:.2f} EUR", 1, align="R")

    pdf.ln(20)

    # --- Footer ---
    pdf.set_font("Arial", "", 9)

    pdf.cell(0, 5, "Vielen Dank fuer Ihr Vertrauen!", ln=True)

    pdf.cell(0, 5, f"IBAN: {firma['iban']}   BIC: {firma['bic']}", ln=True)

    filename = os.path.join("Angebote", f"Angebot_{nummer}.pdf")

    pdf.output(filename)
    st.success(f"✅ Angebot {nummer} готов!")
    with open(filename, "rb") as f:
        st.download_button("Скачать Angebot", f, file_name=f"Angebot_{nummer}.pdf")


def generate_rechnung(proj_id, firma, conn, nummer=None):
    if nummer is None:
        nummer = get_next_document_number("RE")

    pdf = FPDF()
    pdf.add_page()
    pdf.image("logo.png", x=10, y=8, w=35)  # размер логотипа
    pdf.ln(38)  # отступ вниз после логотипа
    pdf.set_auto_page_break(auto=True, margin=15)

    proj_df = pd.read_sql(f"SELECT * FROM projekte WHERE id = {proj_id}", conn)
    if proj_df.empty:
        st.error("Проект не найден!")
        return
    proj = proj_df.iloc[0].to_dict()

    kunde_df = pd.read_sql(f"SELECT * FROM kunden WHERE id = {proj['kunde_id']}", conn)
    if kunde_df.empty:
        st.error("Клиент не найден! Выбери клиента в проекте.")
        return
    kunde = kunde_df.iloc[0].to_dict()

    # --- Header Firma ---
    pdf.set_font("Arial", "B", 14)
    pdf.cell(0, 10, firma["firmenname"], ln=True)

    pdf.set_font("Arial", "", 10)
    pdf.cell(0, 5, firma["strasse"], ln=True)
    pdf.cell(0, 5, f"{firma['plz']} {firma['ort']}", ln=True)
    pdf.cell(0, 5, f"Tel: {firma['telefon']}", ln=True)
    pdf.cell(0, 5, f"Email: {firma['email']}", ln=True)

    pdf.ln(10)

    # --- Kunde ---
    pdf.set_font("Arial", "B", 11)
    pdf.cell(0, 6, "Rechnung an:", ln=True)

    pdf.set_font("Arial", "", 10)
    pdf.cell(0, 5, kunde["name"], ln=True)
    pdf.cell(0, 5, str(kunde.get("strasse", "")), ln=True)
    pdf.cell(0, 5, f"{kunde.get('plz','')} {kunde.get('ort','')}", ln=True)

    pdf.ln(10)

    # === АВТОМАТИЧЕСКИЙ РАСЧЁТ ТРУДОЗАТРАТ + ОТЛАДКА ===
    st.info(f"🔍 Создаём Rechnung для проекта ID: {proj_id}")  # ← отладка 1

    df_zeit = pd.read_sql(
        """
        SELECT 
            m.name,
            COALESCE(SUM(z.stunden),0) as stunden,
            m.stundensatz
        FROM zeiterfassung z
        JOIN mitarbeiter m ON z.mitarbeiter_id = m.id
        WHERE z.projekt_id = ?
        GROUP BY m.name, m.stundensatz
        """,
        conn,
        params=(proj_id,),
    )

    arbeitskosten = 0.0
    if not df_zeit.empty:
        pdf.set_font("Arial", "B", 11)
        pdf.cell(0, 8, "Arbeitsleistung (erfasste Stunden):", ln=True)
        pdf.set_font("Arial", "", 10)

    for _, row in df_zeit.iterrows():

        kosten = row["stunden"] * row["stundensatz"]

        pdf.cell(
            0,
            6,
            f"{row['name']}: {row['stunden']} Std × EUR{row['stundensatz']} = EUR{kosten:.2f}",
            ln=True,
        )

    # --- Titel ---
    pdf.set_font("Arial", "B", 16)
    pdf.cell(0, 10, "RECHNUNG", ln=True)

    pdf.set_font("Arial", "", 10)

    pdf.cell(0, 6, f"Rechnungsnummer: {nummer}", ln=True)
    pdf.cell(0, 6, f"Rechnungsdatum: {date.today()}", ln=True)
    pdf.cell(0, 6, f"Leistungsdatum: {date.today()}", ln=True)
    pdf.cell(0, 6, f"Projekt: {proj['titel']}", ln=True)

    pdf.ln(10)

    # --- Tabelle Header ---
    pdf.set_font("Arial", "B", 10)

    pdf.cell(15, 8, "Pos", 1)
    pdf.cell(80, 8, "Beschreibung", 1)
    pdf.cell(20, 8, "Menge", 1)
    pdf.cell(20, 8, "EH", 1)
    pdf.cell(25, 8, "Preis", 1)
    pdf.cell(25, 8, "Gesamt", 1)
    pdf.ln()

    # --- Positionen ---
    df_pos = pd.read_sql(
        "SELECT * FROM positionen WHERE projekt_id=?", conn, params=(proj_id,)
    )

    pdf.set_font("Arial", "", 10)

    netto = 0
    mwst19 = 0
    mwst7 = 0

    for _, row in df_pos.iterrows():

        beschreibung = str(row.get("beschreibung", ""))[:55]

        menge = float(row.get("menge") or 0)
        preis = float(row.get("preis") or 0)

        gesamt = menge * preis
        netto += gesamt

        mwst = float(row.get("mwst") or 19)

        if mwst == 19:
            mwst19 += gesamt * 0.19
        elif mwst == 7:
            mwst7 += gesamt * 0.07

        pdf.cell(15, 8, str(row.get("pos", "")), 1)
        pdf.cell(80, 8, beschreibung, 1)
        pdf.cell(20, 8, f"{menge:.2f}", 1, align="R")
        pdf.cell(20, 8, str(row.get("einheit", "")), 1)
        pdf.cell(25, 8, f"{preis:.2f} EUR", 1, align="R")
        pdf.cell(25, 8, f"{gesamt:.2f} EUR", 1, align="R")
        pdf.ln()

        brutto = netto + mwst19 + mwst7 + arbeitskosten

    pdf.ln(5)

    # --- Summen ---
    pdf.cell(130)
    pdf.cell(40, 8, "Netto", 1)
    pdf.cell(25, 8, f"{netto:.2f} EUR", 1, align="R")
    pdf.ln()

    pdf.cell(130)
    pdf.cell(40, 8, "MwSt 19%", 1)
    pdf.cell(25, 8, f"{mwst19:.2f} EUR", 1, align="R")
    pdf.ln()

    pdf.cell(130)
    pdf.cell(40, 8, "MwSt 7%", 1)
    pdf.cell(25, 8, f"{mwst7:.2f} EUR", 1, align="R")
    pdf.ln()

    pdf.set_font("Arial", "B", 11)

    pdf.cell(130)
    pdf.cell(40, 8, "Gesamtbetrag", 1)
    pdf.cell(25, 8, f"{brutto:.2f} EUR", 1, align="R")

    pdf.ln(15)

    # --- Zahlungsinfo ---
    pdf.set_font("Arial", "", 9)

    pdf.cell(
        0,
        5,
        firma.get("zahlungsbedingungen", "Zahlbar innerhalb 14 Tagen netto"),
        ln=True,
    )

    pdf.cell(0, 5, f"IBAN: {firma.get('iban','')}  BIC: {firma.get('bic','')}", ln=True)

    filename = os.path.join("Rechnungen", f"Rechnung_{nummer}.pdf")
    pdf.output(filename)
    return filename


def generate_zugferd(proj_id, firma, conn):

    proj = pd.read_sql(
        "SELECT * FROM projekte WHERE id=?", conn, params=(proj_id,)
    ).iloc[0]

    kunde = pd.read_sql(
        "SELECT * FROM kunden WHERE id=?", conn, params=(proj["kunde_id"],)
    ).iloc[0]

    df_pos = pd.read_sql(
        "SELECT * FROM positionen WHERE projekt_id=?", conn, params=(proj_id,)
    )

    netto = 0
    for _, row in df_pos.iterrows():
        menge = float(row["menge"] or 0)
        preis = float(row["preis"] or 0)
        netto += menge * preis

        mwst19 = netto * 0.19
        mwst7 = 0
        brutto = netto + mwst19

    st.info("🔄 Создаём E-Rechnung (PDF + XML)...")

    nummer = get_next_document_number("RE")
    pdf_path = generate_rechnung(proj_id, firma, conn, nummer=nummer)

    xml_file = f"ZUGFeRD_{nummer}.xml"
    xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
    <CrossIndustryInvoice xmlns="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100">
      <ExchangedDocumentContext>
        <GuidelineSpecifiedDocumentContextParameter>
         <ID>urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0</ID>
        </GuidelineSpecifiedDocumentContextParameter>
      </ExchangedDocumentContext>
      <ExchangedDocument>
        <ID>{nummer}</ID>
        <TypeCode>380</TypeCode>
        <IssueDateTime><DateTimeString format="102">{date.today().strftime('%Y%m%d')}</DateTimeString></IssueDateTime>
      </ExchangedDocument>

      <SupplyChainTradeTransaction>
        <ApplicableHeaderTradeAgreement>
          <SellerTradeParty>
            <Name>{firma.get('firmenname', 'eferge')}</Name>
            <PostalTradeAddress>
              <PostcodeCode>{firma.get('plz', '24343')}</PostcodeCode>
              <LineOne>{firma.get('strasse', 'ergeervev')}</LineOne>
              <CityName>{firma.get('ort', 'Dghrr')}</CityName>
              <CountryID>DE</CountryID>
            </PostalTradeAddress>
            <SpecifiedTaxRegistration>
              <ID schemeID="VA">{firma.get('ust_id', 'wedqwe3223')}</ID>
            </SpecifiedTaxRegistration>
          </SellerTradeParty>

          <BuyerTradeParty>
            <Name>{kunde['name']}</Name>
            <PostalTradeAddress>
              <PostcodeCode>{kunde.get('plz', '91555')}</PostcodeCode>
              <LineOne>{kunde.get('strasse', 'Deichmannshnrße 2')}</LineOne>
              <CityName>{kunde.get('ort', 'Feuchwangen')}</CityName>
              <CountryID>DE</CountryID>
            </PostalTradeAddress>
          </BuyerTradeParty>
        </ApplicableHeaderTradeAgreement>

        <ApplicableHeaderTradeSettlement>
          <InvoiceCurrencyCode>EUR</InvoiceCurrencyCode>
          <SpecifiedTradeSettlementHeaderMonetarySummation>
            <LineTotalAmount currencyID="EUR">{netto:.2f}</LineTotalAmount>
            <TaxBasisTotalAmount currencyID="EUR">{netto:.2f}</TaxBasisTotalAmount>
            <TaxTotalAmount currencyID="EUR">{mwst19 + mwst7:.2f}</TaxTotalAmount>
            <GrandTotalAmount currencyID="EUR">{brutto:.2f}</GrandTotalAmount>
          </SpecifiedTradeSettlementHeaderMonetarySummation>
        </ApplicableHeaderTradeSettlement>
      </SupplyChainTradeTransaction>
    </CrossIndustryInvoice>"""

    with open(xml_file, "w", encoding="utf-8") as f:
        f.write(xml_content)

    st.success(f"✅ E-Rechnung {nummer} готова!")

    # Две кнопки
    with open(pdf_path, "rb") as f:
        st.download_button("📄 Скачать PDF", f, file_name=pdf_path, key=f"pdf_{nummer}")

    with open(xml_file, "rb") as f:
        st.download_button(
            "📋 Скачать XML (ZUGFeRD)", f, file_name=xml_file, key=f"xml_{nummer}"
        )


def angebot_zu_rechnung(proj_id, firma, conn):

    st.info("📄 Angebot wird zur Rechnung...")

    nummer = get_next_document_number("RE")

    pdf_path = generate_rechnung(proj_id, firma, conn, nummer)

    st.success(f"Rechnung {nummer} erstellt!")

    with open(pdf_path, "rb") as f:
        st.download_button(
            "📄 Rechnung herunterladen", f, file_name=f"Rechnung_{nummer}.pdf"
        )


# Подсчёт просроченных задач для бейджа
today = date.today().isoformat()
overdue_count = pd.read_sql(
    f"SELECT COUNT(*) FROM aufgaben WHERE faellig < '{today}' AND status != 'Erledigt'",
    conn,
).iloc[0, 0]

# Sidebar меню с бейджем
menu_options = [
    "Dashboard",
    "Kunden",
    "Projekte",
    "Kalkulation",
    "Aufgaben",
    "Dokumente",
]
menu_labels = menu_options.copy()
if overdue_count > 0:
    menu_labels[4] = f"Aufgaben ({overdue_count} überfällig!)"

menu = st.sidebar.selectbox(
    "Menü",
    [
        "Dashboard",
        "Kunden",
        "Projekte",
        "Aufgaben",
        "Kalkulation",
        "Dokumente",
        "💰 Umsatz Dashboard",
        "📦 Archiv Rechnungen",
        "📦 Archiv anzeigen",
        "👷 Mitarbeiter",
        "📅 Baustellen Kalender",
        "🕒 Zeiterfassung",
        "📨 Mahnungen",
    ],
)

# Загрузка данных
kunden_df = pd.read_sql("SELECT * FROM kunden", conn)
projekte_df = pd.read_sql("SELECT * FROM projekte", conn)
firma = pd.read_sql("SELECT * FROM firma WHERE id=1", conn).iloc[0]

if menu == "Dashboard":
    st.header("Dashboard")
    col1, col2, col3 = st.columns(3)
    col1.metric("Aktive Projekte", len(projekte_df))
    col2.metric("Kunden", len(kunden_df))
    col3.metric(
        "Überfällige Aufgaben",
        overdue_count,
        delta_color="inverse" if overdue_count > 0 else "normal",
    )

    # Блок просроченных задач
    overdue_df = pd.read_sql(
        f"SELECT id, titel, verantwortlich, faellig, prioritaet, status FROM aufgaben WHERE faellig < '{today}' AND status != 'Erledigt' ORDER BY faellig ASC",
        conn,
    )
    if not overdue_df.empty:
        st.error(f"**{len(overdue_df)} просроченных задач!**")
        st.dataframe(overdue_df, width="stretch")
        if st.button("Zu Aufgaben gehen"):
            st.session_state["menu"] = "Aufgaben"
            st.rerun()
    else:
        st.success("Keine überfälligen Aufgaben – alles im Griff! ✅")

    st.info("Version 0.6 - Aufgaben mit Badege & PDF mit Fotos")
    st.caption("InnenPro DE © 2026")

elif menu == "Kunden":
    st.header("Kundenverwaltung")
    st.dataframe(kunden_df, width="stretch")

    with st.expander("Neuen Kunden anlegen"):
        with st.form("neu_kunde"):
            name = st.text_input("Name / Firma*")
            strasse = st.text_input("Straße")
            plz = st.text_input("PLZ")
            ort = st.text_input("Ort")
            telefon = st.text_input("Telefon")
            email = st.text_input("E-Mail")
            ust_id = st.text_input("USt-ID")
            submitted = st.form_submit_button("Speichern")
            if submitted and name:
                c.execute(
                    "INSERT INTO kunden (name, strasse, plz, ort, telefon, email, ust_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (name, strasse, plz, ort, telefon, email, ust_id),
                )
                conn.commit()
                st.success("Kunde gespeichert!")
                st.rerun()

elif menu == "Projekte":
    st.header("Projekte")
    with st.expander("Neues Projekt"):
        with st.form("neu_projekt"):
            kunde_id = st.selectbox(
                "Kunde",
                kunden_df["id"],
                format_func=lambda x: (
                    kunden_df[kunden_df["id"] == x]["name"].iloc[0]
                    if not kunden_df.empty
                    else "Kein Kunde"
                ),
            )
            titel = st.text_input("Projektname")
            adresse = st.text_input("Objektadresse")
            start = st.date_input("Startdatum", date.today())
            submitted = st.form_submit_button("Anlegen")
            if submitted:
                c.execute(
                    "INSERT INTO projekte (kunde_id, titel, adresse, start_datum) VALUES (?, ?, ?, ?)",
                    (kunde_id, titel, adresse, start.isoformat()),
                )
                conn.commit()
                st.success("Projekt angelegt!")
                st.rerun()

    st.dataframe(projekte_df, width="stretch")

elif menu == "Kalkulation":
    st.header("Kalkulation")
    if not projekte_df.empty:
        proj_id = st.selectbox(
            "Projekt",
            projekte_df["id"],
            format_func=lambda x: projekte_df[projekte_df["id"] == x]["titel"].iloc[0],
        )
        df_pos = pd.read_sql(
            f"SELECT * FROM positionen WHERE projekt_id = {proj_id}", conn
        )
        edited = st.data_editor(
            (
                df_pos
                if not df_pos.empty
                else pd.DataFrame(
                    columns=[
                        "pos",
                        "beschreibung",
                        "menge",
                        "einheit",
                        "preis",
                        "mwst",
                        "art",
                    ]
                )
            ),
            num_rows="dynamic",
            width="stretch",
            column_config={
                "art": st.column_config.SelectboxColumn(
                    "Art", options=["Arbeit", "Material", "Pauschale"]
                ),
                "mwst": st.column_config.SelectboxColumn("MwSt %", options=[0, 7, 19]),
            },
        )
        if st.button("Speichern"):
            c.execute("DELETE FROM positionen WHERE projekt_id = ?", (proj_id,))
            for _, row in edited.iterrows():
                if pd.notna(row["beschreibung"]):
                    c.execute(
                        "INSERT INTO positionen (projekt_id,pos,beschreibung,menge,einheit,preis,mwst,art) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            proj_id,
                            row.get("pos"),
                            row["beschreibung"],
                            row.get("menge", 0),
                            row.get("einheit"),
                            row.get("preis", 0),
                            row.get("mwst", 19),
                            row.get("art"),
                        ),
                    )
            conn.commit()
            st.success("Gespeichert!")
            st.rerun()
    else:
        st.info("Zuerst ein Projekt anlegen")

elif menu == "Aufgaben":
    st.header("Aufgaben & To-Do")
    if not projekte_df.empty:
        proj_id = st.selectbox(
            "Projekt wählen",
            projekte_df["id"],
            format_func=lambda x: projekte_df[projekte_df["id"] == x]["titel"].iloc[0],
        )

        status_filter = st.multiselect(
            "Status filtern",
            ["Offen", "In Bearbeitung", "Erledigt", "Verzögert"],
            default=["Offen"],
        )

        query = f"SELECT * FROM aufgaben WHERE projekt_id = {proj_id}"
        if status_filter:
            placeholders = ",".join("?" for _ in status_filter)
            query += f" AND status IN ({placeholders})"
        query += " ORDER BY prioritaet DESC, faellig ASC"

        df_aufgaben = pd.read_sql(
            query, conn, params=status_filter if status_filter else None
        )

        if df_aufgaben.empty:
            st.info("Keine Aufgaben für dieses Projekt. Fügen Sie eine hinzu!")
        else:
            today = date.today().isoformat()
            mask_overdue = (df_aufgaben["faellig"] < today) & (
                df_aufgaben["status"] != "Erledigt"
            )
            df_aufgaben["faellig_formatted"] = df_aufgaben["faellig"].astype(str)
            df_aufgaben.loc[mask_overdue, "faellig_formatted"] = (
                "**"
                + df_aufgaben.loc[mask_overdue, "faellig"].astype(str)
                + "** (überfällig!)"
            )

            def highlight_overdue(row):
                if row.name in df_aufgaben[mask_overdue].index:
                    return ["background-color: #41b50e"] * len(row)
                return [""] * len(row)

            st.dataframe(
                df_aufgaben[
                    [
                        "titel",
                        "verantwortlich",
                        "faellig_formatted",
                        "prioritaet",
                        "status",
                    ]
                ].style.apply(highlight_overdue, axis=1),
                width="stretch",
            )

            if st.button("Aufgaben als PDF exportieren (mit Fotos)"):
                pdf = FPDF(orientation="P", unit="mm", format="A4")
                pdf.add_page()
                pdf.set_auto_page_break(
                    auto=True, margin=15
                )  # автоматический разрыв страницы
                pdf.set_left_margin(10)
                pdf.set_right_margin(10)

                # Заголовок
                pdf.set_font("Arial", "B", 14)
                pdf.cell(
                    190,
                    12,
                    f"Aufgaben für Projekt: {projekte_df[projekte_df['id']==proj_id]['titel'].iloc[0]}",
                    ln=1,
                    align="C",
                )
                pdf.set_font("Arial", size=10)
                pdf.cell(190, 8, f"Datum: {date.today()}", ln=1, align="C")
                pdf.ln(15)

                for _, row in df_aufgaben.iterrows():
                    # Название задачи
                    pdf.set_font("Arial", "B", 12)
                    pdf.multi_cell(190, 8, row["titel"], align="L")
                    pdf.ln(3)

                    # Краткая информация (одна строка, перенос)
                    pdf.set_font("Arial", size=10)
                    info_line = f"Verantwortlich: {row['verantwortlich'] or '—'}   |   Fällig: {row['faellig_formatted']}   |   Priorität: {row['prioritaet']}   |   Status: {row['status']}"
                    pdf.multi_cell(190, 6, info_line, align="L")
                    pdf.ln(3)

                    # Описание с принудительным переносом длинных строк
                    beschreibung = row["beschreibung"] or "—"
                    if len(beschreibung) > 110:
                        beschreibung = "\n".join(
                            [
                                beschreibung[i : i + 110]
                                for i in range(0, len(beschreibung), 110)
                            ]
                        )
                    pdf.multi_cell(190, 6, f"Beschreibung: {beschreibung}", align="L")
                    pdf.ln(8)

                    # Фото (слева, с запасом)
                    pdf.ln(5)
                    if row["foto"] and os.path.exists(row["foto"]):
                        y_before = pdf.get_y()
                        try:
                            pdf.image(row["foto"], x=10, y=y_before, w=75, h=50)
                            pdf.set_y(y_before + 55)
                        except:
                            pdf.multi_cell(190, 6, "(Foto nicht verfügbar)", align="L")
                            pdf.set_y(y_before + 10)
                    else:
                        pdf.ln(10)
                    # Разделитель
                    pdf.set_draw_color(180, 180, 180)
                    pdf.line(10, pdf.get_y(), 200, pdf.get_y())
                    pdf.ln(10)

                pdf.output("aufgaben_report.pdf")
                st.success("PDF gespeichert als aufgaben_report.pdf!")
                with open("aufgaben_report.pdf", "rb") as f:
                    st.download_button(
                        "PDF herunterladen", f, file_name="aufgaben_report.pdf"
                    )

            st.subheader("Aufgabe bearbeiten / löschen")
            aufgabe_id = st.number_input("Aufgaben-ID", min_value=1, step=1)
            if aufgabe_id:
                df_single = pd.read_sql(
                    f"SELECT * FROM aufgaben WHERE id = {aufgabe_id} AND projekt_id = {proj_id}",
                    conn,
                )
                if not df_single.empty:
                    row = df_single.iloc[0]
                    with st.form("edit_aufgabe"):
                        edit_titel = st.text_input("Titel", value=row["titel"])
                        edit_beschreibung = st.text_area(
                            "Beschreibung", value=row["beschreibung"]
                        )
                        edit_verantwortlich = st.text_input(
                            "Verantwortlich", value=row["verantwortlich"]
                        )
                        edit_faellig = st.date_input(
                            "Fällig am", value=date.fromisoformat(row["faellig"])
                        )
                        edit_status = st.selectbox(
                            "Status",
                            ["Offen", "In Bearbeitung", "Erledigt", "Verzögert"],
                            index=[
                                "Offen",
                                "In Bearbeitung",
                                "Erledigt",
                                "Verzögert",
                            ].index(row["status"]),
                        )
                        edit_prioritaet = st.selectbox(
                            "Priorität",
                            ["Niedrig", "Mittel", "Hoch"],
                            index=["Niedrig", "Mittel", "Hoch"].index(
                                row["prioritaet"]
                            ),
                        )
                        foto_upload = st.file_uploader(
                            "Foto ändern", type=["jpg", "png", "jpeg"]
                        )

                        col1, col2 = st.columns(2)
                        with col1:
                            if st.form_submit_button("Speichern"):
                                foto_path = row["foto"]
                                if foto_upload:
                                    foto_path = f"aufgaben_fotos/{aufgabe_id}_{foto_upload.name}"
                                    with open(foto_path, "wb") as f:
                                        f.write(foto_upload.getbuffer())
                                c.execute(
                                    """UPDATE aufgaben SET titel=?, beschreibung=?, verantwortlich=?, faellig=?, status=?, prioritaet=?, foto=? WHERE id=?""",
                                    (
                                        edit_titel,
                                        edit_beschreibung,
                                        edit_verantwortlich,
                                        edit_faellig.isoformat(),
                                        edit_status,
                                        edit_prioritaet,
                                        foto_path,
                                        aufgabe_id,
                                    ),
                                )
                                conn.commit()
                                st.success("Gespeichert!")
                                st.rerun()

                        with col2:
                            if st.form_submit_button("Löschen", type="primary"):
                                if row["foto"] and os.path.exists(row["foto"]):
                                    os.remove(row["foto"])
                                c.execute(
                                    "DELETE FROM aufgaben WHERE id = ?", (aufgabe_id,)
                                )
                                conn.commit()
                                st.success("Gelöscht!")
                                st.rerun()

                        if row["foto"] and os.path.exists(row["foto"]):
                            st.image(row["foto"], caption="Aktuelles Foto", width=300)
                else:
                    st.warning("Aufgabe nicht gefunden oder gehört nicht zum Projekt")

            with st.expander("Neue Aufgabe hinzufügen"):
                with st.form("neu_aufgabe"):
                    titel = st.text_input("Titel*")
                    beschreibung = st.text_area("Beschreibung")
                    verantwortlich = st.text_input("Verantwortlich")
                    faellig = st.date_input("Fällig am", date.today())
                    prioritaet = st.selectbox(
                        "Priorität", ["Niedrig", "Mittel", "Hoch"]
                    )
                    foto_upload = st.file_uploader("Foto", type=["jpg", "png", "jpeg"])
                    submitted = st.form_submit_button("Hinzufügen")
                    if submitted and titel:
                        foto_path = None
                        if foto_upload:
                            foto_path = f"aufgaben_fotos/{datetime.now().strftime('%Y%m%d_%H%M%S')}_{foto_upload.name}"
                            with open(foto_path, "wb") as f:
                                f.write(foto_upload.getbuffer())
                        c.execute(
                            "INSERT INTO aufgaben (projekt_id, titel, beschreibung, verantwortlich, faellig, prioritaet, foto) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (
                                proj_id,
                                titel,
                                beschreibung,
                                verantwortlich,
                                faellig.isoformat(),
                                prioritaet,
                                foto_path,
                            ),
                        )
                        conn.commit()
                        st.success("Aufgabe hinzugefügt!")
                        st.rerun()
    else:
        st.info("Zuerst ein Projekt anlegen")

elif menu == "Dokumente":
    st.header("📄 Dokumente generieren")

    # Безопасная загрузка фирмы
    firma_df = pd.read_sql("SELECT * FROM firma WHERE id=1", conn)
    if firma_df.empty:
        firma = pd.Series(
            {
                "firmenname": "Deine Firma GmbH",
                "strasse": "",
                "plz": "",
                "ort": "",
                "telefon": "",
                "email": "",
                "ust_id": "",
                "steuernummer": "",
                "iban": "",
                "bic": "",
                "zahlungsbedingungen": "Zahlbar innerhalb 14 Tagen netto",
            }
        )
    else:
        firma = firma_df.iloc[0]

    # Настройки фирмы (оставляем как было)
    with st.expander("🏢 Firmeneinstellungen"):
        with st.form("firma_form"):
            firmenname = st.text_input("Firmenname", value=firma.get("firmenname", ""))
            strasse = st.text_input(
                "Straße + Hausnummer", value=firma.get("strasse", "")
            )
            plz = st.text_input("PLZ", value=firma.get("plz", ""))
            ort = st.text_input("Ort", value=firma.get("ort", ""))
            telefon = st.text_input("Telefon", value=firma.get("telefon", ""))
            email = st.text_input("E-Mail", value=firma.get("email", ""))
            ust_id = st.text_input("USt-ID", value=firma.get("ust_id", ""))
            steuernummer = st.text_input(
                "Steuernummer", value=firma.get("steuernummer", "")
            )
            iban = st.text_input("IBAN", value=firma.get("iban", ""))
            bic = st.text_input("BIC", value=firma.get("bic", ""))
            zahlungsbed = st.text_input(
                "Zahlungsbedingungen",
                value=firma.get(
                    "zahlungsbedingungen", "Zahlbar innerhalb 14 Tagen netto"
                ),
            )

            if st.form_submit_button("💾 Speichern"):
                c.execute(
                    """UPDATE firma SET firmenname=?, strasse=?, plz=?, ort=?, telefon=?, email=?, ust_id=?, steuernummer=?, iban=?, bic=?, zahlungsbedingungen=? WHERE id=1""",
                    (
                        firmenname,
                        strasse,
                        plz,
                        ort,
                        telefon,
                        email,
                        ust_id,
                        steuernummer,
                        iban,
                        bic,
                        zahlungsbed,
                    ),
                )
                conn.commit()
                st.success("✅ Firmendaten сохранены!")
                st.rerun()

    if projekte_df.empty:
        st.info("Сначала создайте хотя бы один проект")
    else:
        proj_id = st.selectbox(
            "Projekt wählen",
            projekte_df["id"],
            format_func=lambda x: projekte_df[projekte_df["id"] == x]["titel"].iloc[0],
        )

        col1, col2, col3 = st.columns(3)

        with col1:
            if st.button("📝 Angebot erstellen"):
                generate_angebot(
                    proj_id,
                    firma,
                    conn,
                )

        with col2:
            if st.button("📄 Rechnung erstellen"):
                pdf_path = generate_rechnung(
                    proj_id,
                    firma,
                    conn,
                )

                nummer = get_next_document_number("RE")

                c.execute(
                    """INSERT INTO rechnungen (nummer, datum, projekt_id, brutto, status)
                    VALUES (?, ?, ?, ?, 'Entwurf')""",
                    (
                        nummer,
                        date.today().isoformat(),
                        proj_id,
                        0.0,
                    ),
                )
                conn.commit()

                st.success(
                    f"✅ Rechnung {pdf_path.split('_')[-1].replace('.pdf','')} готова!"
                )
                with open(pdf_path, "rb") as f:
                    st.download_button(
                        "Скачать Rechnung", f, file_name=os.path.basename(pdf_path)
                    )

        with col3:
            if st.button("📧 E-Rechnung (ZUGFeRD / XRechnung) herunterladen"):
                # Загружаем данные
                proj = pd.read_sql(
                    f"SELECT * FROM projekte WHERE id = {proj_id}", conn
                ).iloc[0]
                kunde = pd.read_sql(
                    f"SELECT * FROM kunden WHERE id = {proj['kunde_id']}", conn
                ).iloc[0]
                df_pos = pd.read_sql(
                    f"SELECT * FROM positionen WHERE projekt_id = {proj_id}", conn
                )

                nummer = get_next_document_number("RE")
                pdf_path = generate_rechnung(proj_id, firma, conn, nummer=nummer)

                # === ПОЛНЫЙ ZUGFeRD XML с позициями ===
                xml_path = os.path.join("E_Rechnungen", f"ZUGFeRD_{nummer}.xml")

                netto = 0.0
                xml_positions = ""
                for idx, row in df_pos.iterrows():
                    menge = float(row["menge"] or 0)
                    preis = float(row["preis"] or 0)
                    gesamt = menge * preis
                    netto += gesamt

                    xml_positions += f"""
      <IncludedSupplyChainTradeLineItem>
        <AssociatedDocumentLineDocument><LineID>{idx+1}</LineID></AssociatedDocumentLineDocument>
        <SpecifiedTradeProduct><Name>{row['beschreibung']}</Name></SpecifiedTradeProduct>
        <SpecifiedLineTradeAgreement>
          <NetPriceProductTradePrice><ChargeAmount currencyID="EUR">{preis:.2f}</ChargeAmount></NetPriceProductTradePrice>
        </SpecifiedLineTradeAgreement>
        <SpecifiedLineTradeDelivery><BilledQuantity unitCode="C62">{menge}</BilledQuantity></SpecifiedLineTradeDelivery>
        <SpecifiedLineTradeSettlement>
          <ApplicableTradeTax>
            <TypeCode>VAT</TypeCode>
            <CategoryCode>S</CategoryCode>
            <RateApplicablePercent>{int(row['mwst'])}</RateApplicablePercent>
          </ApplicableTradeTax>
        </SpecifiedLineTradeSettlement>
      </IncludedSupplyChainTradeLineItem>"""

                mwst19 = netto * 0.19
                mwst7 = netto * 0.07
                brutto = netto + mwst19 + mwst7

                xml_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<CrossIndustryInvoice xmlns="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100">
  <ExchangedDocumentContext>
    <GuidelineSpecifiedDocumentContextParameter>
      <ID>urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0</ID>
    </GuidelineSpecifiedDocumentContextParameter>
  </ExchangedDocumentContext>
  <ExchangedDocument>
    <ID>{nummer}</ID>
    <TypeCode>380</TypeCode>
    <IssueDateTime><DateTimeString format="102">{date.today().strftime("%Y%m%d")}</DateTimeString></IssueDateTime>
  </ExchangedDocument>
  <SupplyChainTradeTransaction>
    <ApplicableHeaderTradeAgreement>
      <SellerTradeParty>
        <Name>{firma.get('firmenname', '')}</Name>
        <PostalTradeAddress>
          <PostcodeCode>{firma.get('plz', '')}</PostcodeCode>
          <LineOne>{firma.get('strasse', '')}</LineOne>
          <CityName>{firma.get('ort', '')}</CityName>
          <CountryID>DE</CountryID>
        </PostalTradeAddress>
        <SpecifiedTaxRegistration><ID schemeID="VA">{firma.get('ust_id', '')}</ID></SpecifiedTaxRegistration>
      </SellerTradeParty>
      <BuyerTradeParty>
        <Name>{kunde['name']}</Name>
        <PostalTradeAddress>
          <PostcodeCode>{kunde.get('plz', '')}</PostcodeCode>
          <LineOne>{kunde.get('strasse', '')}</LineOne>
          <CityName>{kunde.get('ort', '')}</CityName>
          <CountryID>DE</CountryID>
        </PostalTradeAddress>
      </BuyerTradeParty>
    </ApplicableHeaderTradeAgreement>
    {xml_positions}
    <ApplicableHeaderTradeSettlement>
      <InvoiceCurrencyCode>EUR</InvoiceCurrencyCode>
      <SpecifiedTradeSettlementHeaderMonetarySummation>
        <LineTotalAmount currencyID="EUR">{netto:.2f}</LineTotalAmount>
        <TaxBasisTotalAmount currencyID="EUR">{netto:.2f}</TaxBasisTotalAmount>
        <TaxTotalAmount currencyID="EUR">{mwst19 + mwst7:.2f}</TaxTotalAmount>
        <GrandTotalAmount currencyID="EUR">{brutto:.2f}</GrandTotalAmount>
      </SpecifiedTradeSettlementHeaderMonetarySummation>
    </ApplicableHeaderTradeSettlement>
  </SupplyChainTradeTransaction>
</CrossIndustryInvoice>"""

                with open(xml_path, "w", encoding="utf-8") as f:
                    f.write(xml_content)

                # ZIP
                zip_path = os.path.join("E_Rechnungen", f"E-Rechnung_{nummer}.zip")
                with zipfile.ZipFile(zip_path, "w") as z:
                    z.write(pdf_path)
                    z.write(xml_path)

                st.success(
                    f"✅ Полная ZUGFeRD / XRechnung {nummer} готова (с позициями)!"
                )
                with open(zip_path, "rb") as f:
                    st.download_button(
                        "📦 Скачать ZIP (PDF + ZUGFeRD XML)", f, file_name=zip_path
                    )

                # === ОТПРАВКА RECHNUNG ПО EMAIL ===
    st.subheader("📧 Rechnung per E-Mail versenden")

    rechnungen = pd.read_sql("SELECT nummer FROM rechnungen ORDER BY datum DESC", conn)

    if not rechnungen.empty:
        selected = st.selectbox("Wähle Rechnung", rechnungen["nummer"])
        email_to = st.text_input("E-Mail-Adresse des Kunden", value="")

        if st.button("Rechnung jetzt versenden"):
            if not email_to:
                st.error("Bitte E-Mail eingeben")
            else:
                pdf_path = os.path.join("Rechnungen", f"Rechnung_{selected}.pdf")

                if not os.path.exists(pdf_path):
                    st.error("PDF-Datei nicht gefunden")
                else:
                    try:
                        msg = MIMEMultipart()
                        msg["From"] = "deine.firma@email.de"  # ← ИЗМЕНИ
                        msg["To"] = email_to
                        msg["Subject"] = f"Rechnung {selected}"

                        body = f"""Sehr geehrte Damen und Herren,\n\nanbei finden Sie die Rechnung {selected}.\n\nMit freundlichen Grüßen\n{firma.get('firmenname', 'Ihre Firma')}"""
                        msg.attach(MIMEText(body, "plain"))

                        with open(pdf_path, "rb") as f:
                            part = MIMEBase("application", "octet-stream")
                            part.set_payload(f.read())
                        encoders.encode_base64(part)
                        part.add_header(
                            "Content-Disposition",
                            f"attachment; filename=Rechnung_{selected}.pdf",
                        )
                        msg.attach(part)

                        server = smtplib.SMTP("smtp.gmail.com", 587)  # ← для Gmail
                        server.starttls()
                        server.login(
                            "deine.firma@email.de", "dein-app-passwort"
                        )  # ← ИЗМЕНИ
                        server.send_message(msg)
                        server.quit()

                        st.success(
                            f"✅ Rechnung {selected} wurde an {email_to} gesendet!"
                        )
                    except Exception as e:
                        st.error(f"Fehler: {str(e)}")

elif menu == "💰 Umsatz Dashboard":
    st.header("💰 Umsatz Dashboard")
    st.markdown("---")

    # Загружаем все счета
    df = pd.read_sql(
        """
        SELECT datum, brutto, status 
        FROM rechnungen 
        WHERE status != 'Storniert'
    """,
        conn,
    )

    if df.empty:
        st.info("Пока нет данных. Создайте первую Rechnung!")
    else:
        df["datum"] = pd.to_datetime(df["datum"])
        df["Jahr"] = df["datum"].dt.year
        df["Monat"] = df["datum"].dt.strftime("%Y-%m")

        # KPI
        current_year = date.today().year
        last_year = current_year - 1

        umsatz_heute = df[df["Jahr"] == current_year]["brutto"].sum()
        umsatz_vorjahr = df[df["Jahr"] == last_year]["brutto"].sum()
        delta = umsatz_heute - umsatz_vorjahr

        col1, col2, col3 = st.columns(3)
        col1.metric(
            "Umsatz " + str(current_year),
            f"EUR {umsatz_heute:,.2f}",
            f"EUR {delta:,.2f}",
        )
        col2.metric("Umsatz " + str(last_year), f"EUR {umsatz_vorjahr:,.2f}")
        col3.metric(
            "Offene Rechnungen",
            f"EUR {df[df['status'] != 'Bezahlt']['brutto'].sum():,.2f}",
        )

        # === ГРАФИК КАК В ERP ===
        monthly = df.groupby("Monat")["brutto"].sum().reset_index()
        monthly["Monat"] = pd.to_datetime(monthly["Monat"] + "-01")

        # График прошлого года для сравнения
        monthly_last = (
            df[df["Jahr"] == last_year]
            .groupby(df["datum"].dt.strftime("%Y-%m"))["brutto"]
            .sum()
            .reset_index()
        )
        monthly_last = monthly_last.rename(columns={"datum": "Monat"})
        monthly_last["Monat"] = pd.to_datetime(monthly_last["Monat"] + "-01")

        import plotly.graph_objects as go
        from plotly.subplots import make_subplots

        fig = make_subplots(specs=[[{"secondary_y": True}]])

        # Столбцы — текущий год
        fig.add_trace(
            go.Bar(
                x=monthly["Monat"],
                y=monthly["brutto"],
                name=f"{current_year}",
                marker_color="#1f77b4",
            ),
            secondary_y=False,
        )

        # Линия — накопительный оборот
        fig.add_trace(
            go.Scatter(
                x=monthly["Monat"],
                y=monthly["brutto"].cumsum(),
                name="Kumuliert",
                line=dict(color="#ff7f0e", width=3),
            ),
            secondary_y=True,
        )

        # Линия прошлого года (для сравнения)
        fig.add_trace(
            go.Scatter(
                x=monthly_last["Monat"],
                y=monthly_last["brutto"],
                name=f"{last_year} (Vergleich)",
                line=dict(color="#d62728", dash="dash"),
            ),
            secondary_y=False,
        )

        fig.update_layout(
            title="Umsatz-Entwicklung (Monatlich + Kumuliert)",
            xaxis_title="Monat",
            yaxis_title="Umsatz €",
            yaxis2_title="Kumulierter Umsatz €",
            template="plotly_white",
            hovermode="x unified",
            legend=dict(
                orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1
            ),
        )

        st.plotly_chart(fig, width="stretch")

        # Топ клиентов
        st.subheader("Top 5 Kunden")
        top_kunden = pd.read_sql(
            """
            SELECT k.name as Kunde, SUM(r.brutto) as Umsatz
            FROM rechnungen r
            JOIN projekte p ON r.projekt_id = p.id
            JOIN kunden k ON p.kunde_id = k.id
            GROUP BY k.name
            ORDER BY Umsatz DESC
            LIMIT 5
        """,
            conn,
        )
        st.bar_chart(top_kunden.set_index("Kunde")["Umsatz"])

elif menu == "📦 Archiv Rechnungen":
    st.header("📦 Archiv Rechnungen")
    st.markdown("---")

    # Загружаем все счета + данные клиента и проекта
    df_archiv = pd.read_sql(
        """
        SELECT 
            r.nummer, 
            r.datum, 
            r.brutto,
            r.status,
            k.name as kunde,
            p.titel as projekt
        FROM rechnungen r
        LEFT JOIN projekte p ON r.projekt_id = p.id
        LEFT JOIN kunden k ON p.kunde_id = k.id
        ORDER BY r.datum DESC
    """,
        conn,
    )

    if df_archiv.empty:
        st.info("Пока нет ни одной Rechnung. Создайте первую счёт!")
    else:
        # Фильтры
        col1, col2, col3 = st.columns(3)
        with col1:
            search = st.text_input("🔍 Поиск по номеру / клиенту", "")
        with col2:
            status_filter = st.multiselect(
                "Статус",
                ["Entwurf", "Gesendet", "Bezahlt", "Mahnung", "Storniert"],
                default=["Entwurf", "Gesendet", "Bezahlt"],
            )
        with col3:
            year_filter = st.selectbox(
                "Год",
                ["Все годы"]
                + sorted(df_archiv["datum"].str[:4].unique().tolist(), reverse=True),
            )

        # Применяем фильтры
        df_filtered = df_archiv.copy()
        if search:
            df_filtered = df_filtered[
                df_filtered.astype(str)
                .apply(lambda x: x.str.contains(search, case=False))
                .any(axis=1)
            ]
        if status_filter:
            df_filtered = df_filtered[df_filtered["status"].isin(status_filter)]
        if year_filter != "Все годы":
            df_filtered = df_filtered[df_filtered["datum"].str.startswith(year_filter)]

        # Таблица архива
        st.dataframe(
            df_filtered.style.format({"brutto": "€ {:,.2f}"}),
            width="stretch",
            hide_index=True,
        )

        # Скачивание каждой Rechnung
        st.subheader("Скачать выбранную Rechnung")
        selected_nummer = st.selectbox("Выберите номер счёта", df_filtered["nummer"])

        pdf_file = os.path.join("Rechnungen", f"Rechnung_{selected_nummer}.pdf")

        if os.path.exists(pdf_file):
            with open(pdf_file, "rb") as f:
                st.download_button(
                    label=f"📥 Скачать Rechnung {selected_nummer}",
                    data=f,
                    file_name=f"Rechnung_{selected_nummer}.pdf",
                    mime="application/pdf",
                )
        else:
            st.warning(
                f"Файл Rechnung_{selected_nummer}.pdf не найден в папке Rechnungen/"
            )

elif menu == "📦 Archiv anzeigen":
    st.header("📦 Archiv anzeigen")
    st.markdown("---")

    df_archiv = pd.read_sql(
        """
        SELECT 
            r.nummer,
            r.datum,
            k.name as Kunde,
            p.titel as Projekt,
            r.brutto,
            r.status
        FROM rechnungen r
        LEFT JOIN projekte p ON r.projekt_id = p.id
        LEFT JOIN kunden k ON p.kunde_id = k.id
        ORDER BY r.datum DESC
    """,
        conn,
    )

    if df_archiv.empty:
        st.info("📭 Пока нет ни одной Rechnung")
    else:
        # Фильтры
        col1, col2, col3 = st.columns(3)
        with col1:
            search = st.text_input("🔍 Suche (Nummer / Kunde)", "")
        with col2:
            status_filter = st.multiselect(
                "Status",
                ["Entwurf", "Gesendet", "Bezahlt", "Mahnung", "Storniert"],
                default=["Entwurf", "Gesendet", "Bezahlt"],
            )
        with col3:
            year_filter = st.selectbox(
                "Jahr",
                ["Alle Jahre"]
                + sorted(df_archiv["datum"].str[:4].unique(), reverse=True),
            )

        # Применяем фильтры
        df_show = df_archiv.copy()
        if search:
            df_show = df_show[
                df_show.astype(str)
                .apply(lambda x: x.str.contains(search, case=False))
                .any(axis=1)
            ]
        if status_filter:
            df_show = df_show[df_show["status"].isin(status_filter)]
        if year_filter != "Alle Jahre":
            df_show = df_show[df_show["datum"].str.startswith(year_filter)]

        # Красивая таблица
        st.dataframe(
            df_show.style.format({"brutto": "€ {:,.2f}"}).apply(
                lambda x: [
                    (
                        "background-color: #d4edda"
                        if v == "Bezahlt"
                        else (
                            "background-color: #fff3cd"
                            if v == "Entwurf"
                            else "background-color: #f8d7da"
                        )
                    )
                    for v in x
                ],
                axis=1,
                subset=["status"],
            ),
            width="stretch",
            hide_index=True,
        )

        # Скачивание выбранного счёта
        st.subheader("📥 Rechnung herunterladen")
        selected = st.selectbox("Wähle Rechnung", df_show["nummer"])
        pdf_file = os.path.join("Rechnungen", f"Rechnung_{selected}.pdf")

        if os.path.exists(pdf_file):
            with open(pdf_file, "rb") as f:
                st.download_button(
                    "📥 Rechnung herunterladen", f, file_name=f"Rechnung_{selected}.pdf"
                )
        else:
            st.warning(f"Datei nicht gefunden: {pdf_file}")

elif menu == "👷 Mitarbeiter":
    st.header("👷 Mitarbeiter verwalten")
    st.markdown("---")

    # Создаём таблицу, если её ещё нет
    c.execute(
        """CREATE TABLE IF NOT EXISTS mitarbeiter (
        id INTEGER PRIMARY KEY,
        name TEXT,
        position TEXT,
        telefon TEXT,
        email TEXT,
        stundensatz REAL,
        status TEXT DEFAULT 'aktiv'
    )"""
    )
    conn.commit()

    # Форма добавления нового сотрудника
    with st.expander("➕ Neuen Mitarbeiter anlegen", expanded=False):
        with st.form("neuer_mitarbeiter"):
            name = st.text_input("Name *")
            position = st.text_input("Position (z.B. Monteur, Elektriker)")
            telefon = st.text_input("Telefon")
            email = st.text_input("E-Mail")
            stundensatz = st.number_input(
                "Stundensatz (EUR)", min_value=0.0, value=45.0, step=0.5
            )
            status = st.selectbox("Status", ["aktiv", "inaktiv"], index=0)

            submitted = st.form_submit_button("Mitarbeiter speichern")
            if submitted and name:
                c.execute(
                    """INSERT INTO mitarbeiter 
                             (name, position, telefon, email, stundensatz, status)
                             VALUES (?, ?, ?, ?, ?, ?)""",
                    (name, position, telefon, email, stundensatz, status),
                )
                conn.commit()
                st.success(f"✅ {name} wurde hinzugefügt!")
                st.rerun()

    # Таблица всех сотрудников
    df_mitarbeiter = pd.read_sql("SELECT * FROM mitarbeiter ORDER BY name", conn)

    if df_mitarbeiter.empty:
        st.info("Noch keine Mitarbeiter angelegt.")
    else:
        # Цвета статуса
        def highlight_status(val):
            color = "#d4edda" if val == "aktiv" else "#f8d7da"
            return f"background-color: {color}"

        st.dataframe(
            df_mitarbeiter.style.map(highlight_status, subset=["status"]).format(
                {"stundensatz": "€ {:,.2f}"}
            ),
            width="stretch",
            hide_index=True,
        )

        # Удаление сотрудника
        if st.button("🗑️ Mitarbeiter löschen"):
            to_delete = st.selectbox(
                "Welchen Mitarbeiter löschen?", df_mitarbeiter["name"]
            )
            if st.button("Wirklich löschen?"):
                c.execute("DELETE FROM mitarbeiter WHERE name = ?", (to_delete,))
                conn.commit()
                st.success(f"{to_delete} wurde gelöscht.")
                st.rerun()

elif menu == "📅 Baustellen Kalender":
    st.header("📅 Baustellen-Kalender")
    st.markdown("---")

    from streamlit_calendar import calendar
    from datetime import datetime

    # Загружаем проекты и Aufgaben
    events = []

    # Проекты как события
    projekte = pd.read_sql("SELECT titel, start_datum, status FROM projekte", conn)
    for _, p in projekte.iterrows():
        events.append(
            {
                "title": p["titel"],
                "start": p["start_datum"],
                "end": p["start_datum"],
                "color": "#1f77b4" if p["status"] == "In Bearbeitung" else "#2ca02c",
            }
        )

    # Просроченные Aufgaben (красные)
    today = date.today().isoformat()
    aufgaben = pd.read_sql(
        f"""
        SELECT titel, faellig, projekt_id 
        FROM aufgaben 
        WHERE faellig < '{today}' AND status != 'Erledigt'
    """,
        conn,
    )
    for _, a in aufgaben.iterrows():
        events.append(
            {"title": f"⚠️ {a['titel']}", "start": a["faellig"], "color": "#d62728"}
        )

    # Интерактивный календарь
    calendar_options = {
        "initialView": "dayGridMonth",
        "headerToolbar": {
            "left": "prev,next today",
            "center": "title",
            "right": "dayGridMonth,timeGridWeek,timeGridDay",
        },
        "editable": True,
        "selectable": True,
        "height": 650,
    }

    calendar(events=events, options=calendar_options)

    st.caption("Кликни на событие → перейдёшь к проекту или задаче")

elif menu == "🕒 Zeiterfassung":

    st.header("🕒 Zeiterfassung – Учёт рабочего времени")
    st.markdown("---")
    st.subheader("DEBUG zeiterfassung")

    mitarbeiter_df = pd.read_sql("SELECT id, name, stundensatz FROM mitarbeiter", conn)
    projekt_df = pd.read_sql("SELECT id, titel FROM projekte", conn)

    if mitarbeiter_df.empty or projekt_df.empty:

        st.warning("Сначала добавьте сотрудников и проекты")

    else:

        col1, col2 = st.columns(2)

        with col1:
            mitarbeiter = st.selectbox("Сотрудник", mitarbeiter_df["name"])

        mitarbeiter_id = st.selectbox(
            "Mitarbeiter",
            mitarbeiter_df["id"],
            format_func=lambda x: mitarbeiter_df.loc[
                mitarbeiter_df["id"] == x, "name"
            ].values[0],
        )

        with col2:
            projekt = st.selectbox("Проект", projekt_df["titel"])

        projekt_id = st.selectbox(
            "Projekt",
            projekt_df["id"],
            format_func=lambda x: projekt_df.loc[projekt_df["id"] == x, "titel"].values[
                0
            ],
        )

        datum = st.date_input("Datum")
        stunden = st.number_input("Stunden", min_value=0.5, step=0.5)
        beschreibung = st.text_input("Beschreibung")

        if st.button("Stunden speichern"):

            c = conn.cursor()

            c.execute(
                """
                INSERT INTO zeiterfassung
                (mitarbeiter_id, projekt_id, datum, stunden, beschreibung)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    int(mitarbeiter_id),
                    int(projekt_id),
                    datum.isoformat(),
                    float(stunden),
                    beschreibung,
                ),
            )

            conn.commit()

            st.success("Stunden gespeichert")

    st.markdown("---")
    st.subheader("📊 Записанные часы")

    df = pd.read_sql(
        """
        SELECT 
            z.datum,
            m.name,
            p.titel,
            z.stunden
        FROM zeiterfassung z
        LEFT JOIN mitarbeiter m ON z.mitarbeiter_id = m.id
        LEFT JOIN projekte p ON z.projekt_id = p.id
        ORDER BY z.datum DESC
        """,
        conn,
    )

    st.dataframe(df)

elif menu == "📨 Mahnungen":
    st.header("📨 Mahnungen – Напоминания о просрочке")
    st.markdown("---")

    today = date.today().isoformat()

    # Просроченные счета (более 14 дней + не оплачены)
    df_mahnung = pd.read_sql(
        f"""
        SELECT 
            r.nummer,
            r.datum,
            r.brutto,
            k.name as Kunde,
            p.titel as Projekt,
            (julianday('{today}') - julianday(r.datum)) as tage_ueberfaellig
        FROM rechnungen r
        LEFT JOIN projekte p ON r.projekt_id = p.id
        LEFT JOIN kunden k ON p.kunde_id = k.id
        WHERE r.status != 'Bezahlt' 
          AND date(r.datum) < date('{today}', '-14 days')
        ORDER BY r.datum ASC
    """,
        conn,
    )

    if df_mahnung.empty:
        st.success("🎉 Отлично! Нет просроченных платежей")
    else:
        st.error(f"⚠️ Найдено {len(df_mahnung)} просроченных Rechnungen!")

        st.dataframe(
            df_mahnung.style.format(
                {"brutto": "€ {:,.2f}", "tage_ueberfaellig": "{:.0f} дней"}
            ),
            width="stretch",
        )

        # Отправка Mahnung
        selected = st.selectbox(
            "Выберите Rechnung для напоминания", df_mahnung["nummer"]
        )
        email_to = st.text_input("Email клиента", value="")

        if st.button("📤 Отправить Mahnung"):
            if not email_to:
                st.error("Введите email клиента")
            else:
                pdf_path = os.path.join("Rechnungen", f"Rechnung_{selected}.pdf")

                if os.path.exists(pdf_path):
                    try:
                        msg = MIMEMultipart()
                        msg["From"] = "ваш@email.de"  # ← ИЗМЕНИ
                        msg["To"] = email_to
                        msg["Subject"] = f"Mahnung zur Rechnung {selected}"

                        body = f"""Sehr geehrte Damen und Herren,

leider ist die Rechnung {selected} vom {df_mahnung[df_mahnung['nummer']==selected]['datum'].iloc[0]} 
bis heute nicht beglichen worden.

Bitte überweisen Sie den offenen Betrag innerhalb von 7 Tagen.

Mit freundlichen Grüßen
{firma.get('firmenname', 'Ihre Firma')}
"""
                        msg.attach(MIMEText(body, "plain"))

                        with open(pdf_path, "rb") as f:
                            part = MIMEBase("application", "octet-stream")
                            part.set_payload(f.read())
                        encoders.encode_base64(part)
                        part.add_header(
                            "Content-Disposition",
                            f"attachment; filename=Rechnung_{selected}.pdf",
                        )
                        msg.attach(part)

                        server = smtplib.SMTP("smtp.gmail.com", 587)
                        server.starttls()
                        server.login("ваш@email.de", "ваш-app-password")  # ← ИЗМЕНИ
                        server.send_message(msg)
                        server.quit()

                        # Меняем статус
                        c.execute(
                            "UPDATE rechnungen SET status = 'Mahnung' WHERE nummer = ?",
                            (selected,),
                        )
                        conn.commit()

                        st.success(f"✅ Mahnung для {selected} отправлена!")
                        st.rerun()

                    except Exception as e:
                        st.error(f"Ошибка: {str(e)}")
                else:
                    st.error("PDF-файл не найден")

df_rechnungen = pd.read_sql(
    "SELECT nummer, datum, status FROM rechnungen ORDER BY datum DESC", conn
)


# Красивые цвета статусов
def color_status(val):
    color = {
        "Entwurf": "#6f5c1a",
        "Gesendet": "#0e6c7d",
        "Bezahlt": "#7e8981",
        "Mahnung": "#9f5e63",
        "Storniert": "#611b21",
    }.get(val, "#ffffff")
    return f"background-color: {color}"


st.dataframe(
    df_rechnungen.style.map(color_status, subset=["status"]),
    width="stretch",
)

# Смена статуса
if not df_rechnungen.empty:
    re_id = st.selectbox("Выбери счёт для смены статуса", df_rechnungen["nummer"])
    new_status = st.selectbox(
        "Новый статус", ["Entwurf", "Gesendet", "Bezahlt", "Mahnung", "Storniert"]
    )
    if st.button("Обновить статус"):
        c.execute(
            "UPDATE rechnungen SET status = ? WHERE nummer = ?", (new_status, re_id)
        )
        conn.commit()
        st.success("Статус обновлён!")
        st.rerun()

st.caption("InnenPro DE by DenisCovID-91 © 2026 - Dein persönlicher Handwerks-Manager")
