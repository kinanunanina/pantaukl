import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import re
import html

WIB = timezone(timedelta(hours=7))
SEKARANG = datetime.now(WIB)
BATAS_7_HARI = SEKARANG - timedelta(days=7)

def bersihkan_teks(teks):
    if not teks:
        return ""
    teks = html.unescape(teks)
    teks = re.sub(r'<[^>]+>', ' ', teks)
    teks = re.sub(r'\s+', ' ', teks).strip()
    return teks

def parse_tanggal(tgl_str):
    if not tgl_str:
        return None
    tgl_str = tgl_str.strip()
    try:
        dt = parsedate_to_datetime(tgl_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(WIB)
    except Exception:
        pass
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(tgl_str[:19], fmt[:len(tgl_str[:19])])
            return dt.replace(tzinfo=WIB)
        except Exception:
            continue
    return None

def ambil_xml(url):
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read()

def ekstrak_rss(xml_bytes, max_item=25):
    hasil = []
    root = ET.fromstring(xml_bytes)
    items = root.findall('.//item')
    if not items:
        items = root.findall('.//{http://www.w3.org/2005/Atom}entry')
    for item in items[:max_item]:
        judul = ""
        link = ""
        tgl_raw = ""
        ringkasan = ""
        for child in item:
            tag = child.tag.split('}')[-1].lower()
            if tag == 'title':
                judul = bersihkan_teks(child.text)
            elif tag == 'link':
                link = (child.text or child.attrib.get('href', '')).strip()
            elif tag in ('pubdate', 'published', 'updated', 'date'):
                tgl_raw = child.text or ""
            elif tag in ('description', 'summary', 'content'):
                if not ringkasan:
                    ringkasan = bersihkan_teks(child.text)[:240]
        dt = parse_tanggal(tgl_raw)
        if dt and dt < BATAS_7_HARI:
            continue
        if judul and link:
            hasil.append({
                "judul": judul,
                "link": link,
                "tanggal": dt.strftime("%d %b %Y, %H:%M WIB") if dt else "7 hari terakhir",
                "timestamp": int(dt.timestamp()) if dt else int(SEKARANG.timestamp()),
                "ringkasan": ringkasan
            })
    return hasil

def ambil_rilis_kl(kl):
    rilis = []
    # 1. Coba ambil langsung dari RSS resmi K/L
    if kl.get("feed"):
        try:
            xml_data = ambil_xml(kl["feed"])
            rilis = ekstrak_rss(xml_data)
        except Exception as e:
            print(f"[Info] Feed langsung {kl['id']} gagal ({e}), pakai jalur cadangan...")

    # 2. Jalur cadangan resmi berbasis domain .go.id (7 hari terakhir)
    if not rilis:
        domain = urllib.parse.urlparse(kl["web"]).netloc
        query = urllib.parse.quote(f'site:{domain} when:7d')
        fallback_url = f"https://news.google.com/rss/search?q={query}&hl=id&gl=ID&ceid=ID:id"
        try:
            xml_data = ambil_xml(fallback_url)
            rilis = ekstrak_rss(xml_data)
        except Exception as e:
            print(f"[Gagal] Cadangan {kl['id']} juga gagal: {e}")

    rilis.sort(key=lambda x: x["timestamp"], reverse=True)
    return rilis

def main():
  try:
    with open("daftar_kl.json", "r", encoding="utf-8") as f:
      daftar_kl = json.loads(f.read(), strict=False)
  except Exception as e:
    print(f"[Error] Gagal membaca daftar_kl.json: {e}")
    daftar_kl = []

  output = {
      "terakhir_diperbarui": SEKARANG.strftime("%d %b %Y, %H:%M WIB"),
      "instansi": [],
  }

  for kl in daftar_kl:
    print(f"Memeriksa: {kl.get('nama', 'Instansi')}...")
    daftar_rilis = ambil_rilis_kl(kl)
    output["instansi"].append({
        "id": kl.get("id", ""),
        "nama": kl.get("nama", ""),
        "kategori": kl.get("kategori", ""),
        "web": kl.get("web", ""),
        "jumlah_rilis": len(daftar_rilis),
        "rilis": daftar_rilis,
    })

  with open("data_rilis.json", "w", encoding="utf-8") as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

  print("Selesai memperbarui data_rilis.json!")

if __name__ == "__main__":
    main()
