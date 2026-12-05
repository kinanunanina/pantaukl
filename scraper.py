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
AWAL_HARI_INI = SEKARANG.replace(hour=0, minute=0, second=0, microsecond=0)
AWAL_KEMARIN = AWAL_HARI_INI - timedelta(days=1)
BATAS_7_HARI = SEKARANG - timedelta(days=7)

KATA_MENDESAK = {
    # Kebijakan, regulasi, dan keputusan strategis (bobot 3)
    "perppu": 3, "peraturan pemerintah": 3, "permen": 3, "peraturan menteri": 3,
    "keputusan": 3, "instruksi": 3, "darurat": 3, "peringatan dini": 3, "status siaga": 3,
    "larangan": 3, "pencabutan": 3, "sanksi": 3, "tarif": 3, "cukai": 3, "pajak": 3,
    "suku bunga": 3, "bi-rate": 3, "inflasi": 3, "kurs": 3, "nilai tukar": 3, "defisit": 3,
    "apbn": 3, "subsidi": 3, "bantuan sosial": 3, "bansos": 3, "kuota": 3, "impor": 3, "ekspor": 3,

    # Hukum, penindakan, keamanan, dan kebencanaan (bobot 3)
    "tersangka": 3, "ditahan": 3, "ott": 3, "operasi tangkap tangan": 3, "korupsi": 3,
    "penyidikan": 3, "sidang": 3, "vonis": 3, "buronan": 3, "evakuasi": 3, "banjir": 3,
    "gempa": 3, "tsunami": 3, "erupsi": 3, "longsor": 3, "kebakaran": 3, "kecelakaan": 3,

    # Topik berdampak luas / indikator ekonomi & publik (bobot 2)
    "harga": 2, "pangan": 2, "beras": 2, "bbm": 2, "listrik": 2, "gas": 2, "lpg": 2, "elpiji": 2,
    "upah": 2, "ump": 2, "phk": 2, "tenaga kerja": 2, "investasi": 2, "anggaran": 2,
    "wabah": 2, "klb": 2, "vaksin": 2, "bpjs": 2, "pemilu": 2, "pilkada": 2, "sengketa": 2
}

POLA_SEREMONIAL = [
    "kunjungan kerja", "kunker", "audiensi", "silaturahmi", "peresmian", "resmikan",
    "meresmikan", "upacara", "peringatan hari", "hut ke-", "ulang tahun", "pameran",
    "festival", "lomba", "buka puasa", "halal bihalal", "penyerahan simbolis",
    "terima kunjungan", "menerima kunjungan", "ramah tamah", "apel pagi"
]

# Prioritas tinggi: Asia Tenggara, Singapura, China, Amerika Serikat, Asia
NEGARA_PRIORITAS_TINGGI = {
    "singapura": 4, "singapore": 4,
    "china": 4, "tiongkok": 4, "rrc": 4, "beijing": 4,
    "amerika serikat": 4, "amerika": 3, "as ": 3, "washington": 3,
    "asia tenggara": 4, "asean": 4,
    "asia": 3, "indo-pasifik": 3, "indopasifik": 3,
    "malaysia": 3, "thailand": 3, "vietnam": 3, "filipina": 3, "brunei": 3,
    "myanmar": 3, "laos": 3, "kamboja": 3, "timor leste": 3
}

# Negara / kawasan / istilah hubungan luar negeri lainnya
NEGARA_DAN_KAWASAN_LAIN = [
    "jepang", "korea selatan", "korea utara", "india", "australia", "selandia baru",
    "inggris", "prancis", "jerman", "belanda", "rusia", "ukraina", "timur tengah",
    "arab saudi", "uni emirat arab", "uae", "qatar", "turki", "iran", "israel",
    "palestina", "mesir", "afrika selatan", "brasil", "kanada", "eropa", "uni eropa",
    "pbb", "perserikatan bangsa-bangsa", "g20", "brics", "apec", "wto"
]

ISTILAH_HUBUNGAN_LN = [
    "hubungan luar negeri", "luar negeri", "diplomasi", "diplomatik", "bilateral",
    "multilateral", "kerja sama internasional", "kerjasama internasional", "kerja sama luar negeri",
    "duta besar", "dubes", "konsulat", "kjri", "kbri", "menlu", "menteri luar negeri",
    "kunjungan kenegaraan", "pertemuan bilateral", "ktt", "summit", "perjanjian internasional",
    "nota kesepahaman", "mou", "perdagangan internasional", "ekspor impor", "impor ekspor",
    "bebas visa", "wni di luar negeri", "perlindungan wni", "sengketa perbatasan", "zee",
    "laut china selatan", "laut tiongkok selatan"
]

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

def nilai_prioritas(judul, ringkasan=""):
    teks = f"{judul} {ringkasan}".lower()
    skor = 0
    alasan = []

    if re.search(r'\bpp\b', teks):
        skor += 3
        alasan.append("pp")

    for kata, bobot in KATA_MENDESAK.items():
        if kata in teks:
            skor += bobot
            label_bersih = kata.strip()
            if label_bersih not in alasan and len(alasan) < 3:
                alasan.append(label_bersih)

    penalti_seremonial = 0
    for pola in POLA_SEREMONIAL:
        if pola in teks:
            penalti_seremonial += 2

    if penalti_seremonial > 0 and skor < 3:
        skor -= penalti_seremonial

    terpenting = skor >= 3
    return skor, terpenting, alasan

def deteksi_luar_negeri(judul, ringkasan="", nama_kl=""):
    teks = f"{judul} {ringkasan}".lower()
    nama_bawah = (nama_kl or "").lower()
    skor_ln = 0
    tag_ln = []

    for kata, bobot in NEGARA_PRIORITAS_TINGGI.items():
        if kata.strip() == "as":
            cocok = bool(re.search(r'\bas\b', teks))
        else:
            cocok = kata in teks
        if cocok:
            skor_ln += bobot
            label = kata.strip().upper() if kata.strip() in ("asean", "rrc", "as") else kata.strip().title()
            if label not in tag_ln:
                tag_ln.append(label)

    for negara in NEGARA_DAN_KAWASAN_LAIN:
        if re.search(r'\b' + re.escape(negara) + r'\b', teks):
            skor_ln += 2
            label = negara.upper() if len(negara) <= 4 else negara.title()
            if label not in tag_ln:
                tag_ln.append(label)

    ada_istilah_ln = False
    for istilah in ISTILAH_HUBUNGAN_LN:
        if re.search(r'\b' + re.escape(istilah) + r'\b', teks):
            skor_ln += 2
            ada_istilah_ln = True
            if istilah.upper() in ("MOU", "KTT", "ZEE") and istilah.upper() not in tag_ln:
                tag_ln.append(istilah.upper())

    if "luar negeri" in nama_bawah and not tag_ln:
        skor_ln += 1

    luar_negeri = skor_ln >= 3 or (skor_ln >= 2 and ada_istilah_ln)
    return luar_negeri, skor_ln, tag_ln[:3]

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

def ekstrak_rss(xml_bytes, nama_kl="", max_item=15, wajib_7_hari=True):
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
                    ringkasan = bersihkan_teks(child.text)[:260]

        dt = parse_tanggal(tgl_raw)
        if wajib_7_hari and dt and dt < BATAS_7_HARI:
            continue

        hari_ini = bool(dt and dt >= AWAL_HARI_INI)
        kemarin = bool(dt and AWAL_KEMARIN <= dt < AWAL_HARI_INI)
        skor, terpenting, tag_isu = nilai_prioritas(judul, ringkasan)
        luar_negeri, skor_ln, tag_ln = deteksi_luar_negeri(judul, ringkasan, nama_kl)

        if judul and link:
            hasil.append({
                "judul": judul,
                "link": link,
                "tanggal": dt.strftime("%d %b %Y, %H:%M WIB") if dt else "Terbaru",
                "timestamp": int(dt.timestamp()) if dt else int(SEKARANG.timestamp()),
                "hari_ini": hari_ini,
                "kemarin": kemarin,
                "terpenting": terpenting,
                "skor_prioritas": skor,
                "tag_isu": tag_isu,
                "luar_negeri": luar_negeri,
                "skor_ln": skor_ln,
                "tag_ln": tag_ln,
                "ringkasan": ringkasan
            })
    return hasil

def ambil_google_news(query, nama_kl="", max_item=12):
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=id&gl=ID&ceid=ID:id"
    try:
        xml_data = ambil_konten(url)
        return ekstrak_rss(xml_data, nama_kl=nama_kl, max_item=max_item, wajib_7_hari=False)
    except Exception as e:
        print(f"[Info] Google News gagal ({query}): {e}")
        return []

def ambil_rilis_kl(kl):
    rilis = []
    nama = kl.get("nama", "").strip()
    web = kl.get("web", "").strip()
    domain = urllib.parse.urlparse(web).netloc.lower() if web else ""
    domain_bersih = domain[4:] if domain.startswith("www.") else domain

    if kl.get("feed"):
        try:
            xml_data = ambil_konten(kl["feed"])
            rilis = ekstrak_rss(xml_data, nama_kl=nama, max_item=15, wajib_7_hari=True)
            if not rilis:
                rilis = ekstrak_rss(xml_data, nama_kl=nama, max_item=10, wajib_7_hari=False)
        except Exception as e:
            print(f"[Info] Feed {kl.get('id')} gagal: {e}")

    if not rilis and domain_bersih:
        query_situs = f'site:{domain_bersih} (berita OR "siaran pers" OR publikasi OR rilis OR news)'
        rilis = ambil_google_news(query_situs, nama_kl=nama, max_item=12)

    if not rilis and nama:
        query_umum = f'"{nama}" ("siaran pers" OR berita OR rilis)'
        rilis = ambil_google_news(query_umum, nama_kl=nama, max_item=10)

    rilis.sort(key=lambda x: (x["skor_prioritas"], x["timestamp"]), reverse=True)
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
            "jumlah_hari_ini": sum(1 for r in daftar_rilis if r.get("hari_ini")),
            "jumlah_kemarin": sum(1 for r in daftar_rilis if r.get("kemarin")),
            "jumlah_terpenting": sum(1 for r in daftar_rilis if r.get("terpenting")),
            "jumlah_luar_negeri": sum(1 for r in daftar_rilis if r.get("luar_negeri")),
            "rilis": daftar_rilis
        })

    with open("data_rilis.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("Selesai memperbarui data_rilis.json!")

if __name__ == "__main__":
    main()
