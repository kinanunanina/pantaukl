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
    teks = html.unescape(str(teks))
    teks = re.sub(r'<[^>]+>', ' ', teks)
    teks = re.sub(r'\s+', ' ', teks).strip()
    return teks

def parse_tanggal(tgl_str):
    if not tgl_str:
        return None
    tgl_str = str(tgl_str).strip()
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

def ambil_konten(url):
    req = urllib.request.Request(
        url,
        headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
            'Accept': 'application/rss+xml, application/xml, text/xml, text/html, */*'
        }
    )
    with urllib.request.urlopen(req, timeout=12) as resp:
        return resp.read()

def ekstrak_rss(xml_bytes, max_item=15, wajib_7_hari=True):
    hasil = []
    if not xml_bytes:
        return hasil
    try:
        root = ET.fromstring(xml_bytes)
    except Exception:
        return hasil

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
                link = (child.text or child.attrib.get('href', '') or '').strip()
            elif tag in ('pubdate', 'published', 'updated', 'date'):
                tgl_raw = child.text or ""
            elif tag in ('description', 'summary', 'content'):
                if not ringkasan:
                    ringkasan = bersihkan_teks(child.text)[:220]

        dt = parse_tanggal(tgl_raw)
        if wajib_7_hari and dt and dt < BATAS_7_HARI:
            continue

        if judul and link:
            hasil.append({
                "judul": judul,
                "link": link,
                "tanggal": dt.strftime("%d %b %Y, %H:%M WIB") if dt else "Terbaru",
                "timestamp": int(dt.timestamp()) if dt else int(SEKARANG.timestamp()),
                "ringkasan": ringkasan
            })
    return hasil

def ambil_google_news(query, max_item=12):
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=id&gl=ID&ceid=ID:id"
    try:
        xml_data = ambil_konten(url)
        return ekstrak_rss(xml_data, max_item=max_item, wajib_7_hari=False)
    except Exception as e:
        print(f"[Info] Google News gagal ({query}): {e}")
        return []

def ambil_rilis_kl(kl):
    rilis = []
    nama = kl.get("nama", "").strip()
    web = kl.get("web", "").strip()
    domain = urllib.parse.urlparse(web).netloc.lower() if web else ""
    if domain.startswith("www."):
        domain_bersih = domain[4:]
    else:
        domain_bersih = domain

    # 1. Coba RSS resmi jika ada
    if kl.get("feed"):
        try:
            xml_data = ambil_konten(kl["feed"])
            rilis = ekstrak_rss(xml_data, max_item=15, wajib_7_hari=True)
            if not rilis:
                rilis = ekstrak_rss(xml_data, max_item=10, wajib_7_hari=False)
        except Exception as e:
            print(f"[Info] Feed {kl.get('id')} gagal: {e}")

    # 2. Prioritaskan kanal berita / siaran pers langsung di domain resmi K/L
    if not rilis and domain_bersih:
        query_situs = f'site:{domain_bersih} (berita OR "siaran pers" OR publikasi OR rilis OR news)'
        rilis = ambil_google_news(query_situs, max_item=12)

    # 3. Cadangan jika domain resmi K/L jarang terindeks: cari pemberitaan resmi instansi tersebut
    if not rilis and nama:
        query_umum = f'"{nama}" ("siaran pers" OR berita OR rilis)'
        rilis = ambil_google_news(query_umum, max_item=10)

    rilis.sort(key=lambda x: x["timestamp"], reverse=True)
    return rilis

def main():
    daftar_kl = []
    try:
        with open("daftar_kl.json", "r", encoding="utf-8") as f:
            mentah = f.read()
        start = mentah.find("[")
        end = mentah.rfind("]")
        if start != -1 and end != -1 and end > start:
            daftar_kl = json.loads(mentah[start:end + 1], strict=False)
    except Exception as e:
        print(f"[Error] Gagal membaca daftar_kl.json: {e}")
        daftar_kl = []

    print(f"Jumlah instansi terbaca: {len(daftar_kl)}")

    output = {
        "terakhir_diperbarui": SEKARANG.strftime("%d %b %Y, %H:%M WIB"),
        "instansi": []
    }

    for kl in daftar_kl:
        nama = kl.get("nama", "Instansi")
        print(f"Memeriksa: {nama}...")
        daftar_rilis = ambil_rilis_kl(kl)
        output["instansi"].append({
            "id": kl.get("id", ""),
            "nama": nama,
            "kategori": kl.get("kategori", ""),
            "web": kl.get("web", ""),
            "jumlah_rilis": len(daftar_rilis),
            "rilis": daftar_rilis
        })

    with open("data_rilis.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("Selesai memperbarui data_rilis.json!")

if __name__ == "__main__":
    main()
