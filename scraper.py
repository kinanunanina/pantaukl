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
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.read()

def ekstrak_rss(xml_bytes, max_item=25):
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

def ekstrak_html_link(html_bytes, base_url, max_item=15):
    hasil = []
    if not html_bytes:
        return hasil
    teks_html = html_bytes.decode("utf-8", errors="ignore")
    domain_dasar = urllib.parse.urlparse(base_url).netloc.lower()
    for match in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', teks_html, flags=re.IGNORECASE | re.DOTALL):
        href = html.unescape(match.group(1)).strip()
        judul = bersihkan_teks(match.group(2))
        if len(judul) < 25 or len(judul) > 220:
            continue
        if href.startswith("#") or href.lower().startswith("javascript:") or href.lower().startswith("mailto:"):
            continue
        full_url = urllib.parse.urljoin(base_url, href)
        parsed = urllib.parse.urlparse(full_url)
        if parsed.netloc.lower() != domain_dasar:
            continue
        path_bawah = parsed.path.lower()
        if any(k in path_bawah for k in ("/berita/", "/siaran-pers/", "/press-release/", "/news/", "/publikasi/", "/artikel/", "/detail/")):
            if not any(x["link"] == full_url for x in hasil):
                hasil.append({
                    "judul": judul,
                    "link": full_url,
                    "tanggal": "7 hari terakhir",
                    "timestamp": int(SEKARANG.timestamp()),
                    "ringkasan": ""
                })
        if len(hasil) >= max_item:
            break
    return hasil

def ambil_rilis_kl(kl):
    rilis = []
    if kl.get("feed"):
        try:
            xml_data = ambil_konten(kl["feed"])
            rilis = ekstrak_rss(xml_data)
        except Exception as e:
            print(f"[Info] Feed {kl.get('id')} gagal: {e}")

    if not rilis and kl.get("web"):
        try:
            domain = urllib.parse.urlparse(kl["web"]).netloc
            if domain:
                query = urllib.parse.quote(f'site:{domain} when:7d')
                fallback_url = f"https://news.google.com/rss/search?q={query}&hl=id&gl=ID&ceid=ID:id"
                xml_data = ambil_konten(fallback_url)
                rilis = ekstrak_rss(xml_data)
        except Exception as e:
            print(f"[Info] Cadangan RSS {kl.get('id')} gagal: {e}")

    if not rilis and kl.get("web"):
        try:
            html_data = ambil_konten(kl["web"])
            rilis = ekstrak_html_link(html_data, kl["web"])
        except Exception as e:
            print(f"[Info] Cadangan Web {kl.get('id')} gagal: {e}")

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
        print(f"Memeriksa: {kl.get('nama', 'Instansi')}...")
        daftar_rilis = ambil_rilis_kl(kl)
        output["instansi"].append({
            "id": kl.get("id", ""),
            "nama": kl.get("nama", ""),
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
