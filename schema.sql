-- §14a EnWG Preisdatenbank (steuerbare Verbrauchseinrichtungen), Niederspannung ohne Leistungsmessung.
-- Alle Preise NETTO (wie im Preisblatt). Brutto bei Bedarf mit 19 % USt berechnen.

CREATE TABLE IF NOT EXISTS vnb (
  vnb_id              TEXT PRIMARY KEY,  -- vnbdigital-ID
  name                TEXT NOT NULL,
  bdew_code           TEXT UNIQUE,       -- 13-stellige Marktpartner-ID (Netzbetreiber Strom)
  website             TEXT,
  plz                 TEXT,
  ort                 TEXT,
  spannungsebenen     TEXT,              -- aus vnbdigital, z. B. "Niederspannung,Mittelspannung"
  -- Für Folgeläufe: stabile Einstiegsseite, auf der das jeweils aktuelle Preisblatt verlinkt ist
  netzentgelt_seite_url TEXT,
  letzte_pruefung     DATE,              -- wann zuletzt nach neuen Preisblättern gesucht wurde
  quelle_stammdaten   TEXT               -- z. B. vnbdigital
);

CREATE TABLE IF NOT EXISTS preisblatt (
  vnb_id          TEXT NOT NULL REFERENCES vnb(vnb_id),
  jahr            INTEGER NOT NULL,      -- 2026, 2027, ...
  gueltig_ab      DATE,
  status          TEXT,                  -- endgueltig | vorlaeufig | nicht_gefunden
  preisblatt_url  TEXT,                  -- direkter Link auf das PDF
  quelle_seite_url TEXT,                 -- Seite, die auf das PDF verlinkt
  seite           TEXT,                  -- Seite(n) des §14a-Abschnitts im PDF
  pdf_sha256      TEXT,                  -- erkennt geänderte PDFs bei gleicher URL
  -- Referenz: Standard-Netzentgelt NS ohne Leistungsmessung
  std_grundpreis_eur_a     REAL,
  std_arbeitspreis_ct_kwh  REAL,
  -- Modul 1: pauschale Netzentgeltreduzierung (€/a)
  m1_reduzierung_eur_a     REAL,
  -- Modul 2: prozentuale Reduzierung des Arbeitspreises (separater Zählpunkt)
  m2_grundpreis_eur_a      REAL,
  m2_arbeitspreis_ct_kwh   REAL,
  -- Modul 3: zeitvariables Netzentgelt (nur zusammen mit Modul 1)
  m3_ht_ct_kwh             REAL,
  m3_st_ct_kwh             REAL,
  m3_nt_ct_kwh             REAL,
  m3_quartale_aktiv        TEXT,         -- z. B. "1,4"
  abgerufen_am    DATE,
  hinweise        TEXT,
  PRIMARY KEY (vnb_id, jahr)
);

-- Zeitfenster Modul 3: eine Zeile je Quartal, Stufe und Fenster (nur HT/NT; übrige Zeit = ST)
CREATE TABLE IF NOT EXISTS m3_zeitfenster (
  vnb_id   TEXT NOT NULL,
  jahr     INTEGER NOT NULL,
  quartal  INTEGER NOT NULL CHECK (quartal BETWEEN 1 AND 4),
  stufe    TEXT NOT NULL CHECK (stufe IN ('HT','ST','NT')),
  von      TEXT NOT NULL,                -- "HH:MM"
  bis      TEXT NOT NULL,                -- "HH:MM" (24:00 = Tagesende)
  FOREIGN KEY (vnb_id, jahr) REFERENCES preisblatt(vnb_id, jahr)
);

-- Smart-Meter-Roll-out: Ausstattungsquote des grundzuständigen Messstellenbetreibers (gMSB) nach BNetzA,
-- je VNB der jeweils aktuelle Stand (unabhängig vom Preisblatt-Jahr). Quoten in Prozent.
CREATE TABLE IF NOT EXISTS rollout_quote (
  vnb_id              TEXT PRIMARY KEY REFERENCES vnb(vnb_id),
  stichtag            DATE NOT NULL,     -- Datenstand der Meldung, z. B. 2026-06-30 für H1 2026
  msb_name            TEXT NOT NULL,     -- Name des gMSB in der BNetzA-Tabelle
  quote_pflicht       REAL,              -- Ausstattungsquote ohne optionale Einbaufälle (§ 45 MsbG, Ziel 20 % bis Ende 2025)
  quote_mit_optional  REAL,              -- gesetzliche Ausstattungsquote mit optionalen Einbaufällen
  kooperation         INTEGER,           -- 1 = Quote gilt für eine Kooperation mehrerer gMSB (§ 45 Abs. 1 S. 3 MsbG)
  hinweise            TEXT,
  quelle_url          TEXT,
  abgerufen_am        DATE
);

-- Netzform (Systemart nach Art der Erdverbindung, DIN VDE 0100-100) im Niederspannungsnetz des VNB, soweit er sie
-- veröffentlicht, meist in der TAB-Ergänzung. Gilt für das Netz an der Übergabestelle (Hausanschlusskasten), nicht für
-- die Kundenanlage. Für eine einzelne Adresse verbindlich ist nur die Auskunft des Netzbetreibers.
CREATE TABLE IF NOT EXISTS netzform (
  vnb_id        TEXT PRIMARY KEY REFERENCES vnb(vnb_id),
  netzform      TEXT NOT NULL CHECK (netzform IN ('TN','TT','TN/TT')),  -- TN/TT = gebietsabhängig
  angabe        TEXT,                    -- Aussage des VNB, wörtlich oder knapp zusammengefasst
  ausnahmen     TEXT,                    -- genannte Ausnahmen, z. B. Freileitungsanschlüsse im TT-System
  quelle_url    TEXT,                    -- Dokument oder Seite mit der Aussage
  quelle_art    TEXT,                    -- TAB | TAB-Ergaenzung | Webseite | Hinweis
  abgerufen_am  DATE,
  hinweise      TEXT
);

-- Herkunft der Datenbank: Version (Datum und Commit des Datenstands), Bauzeit. Eine Zeile je Schlüssel.
CREATE TABLE IF NOT EXISTS meta (
  schluessel TEXT PRIMARY KEY,           -- version, jahr, commit, lizenz, gebaut_am
  wert       TEXT NOT NULL
);
