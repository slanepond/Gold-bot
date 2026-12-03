# Gold Structure Bot (คลาวด์)

บอทวิเคราะห์ราคาทอง XAU/USD หลาย Timeframe (5m–1M) ด้วย Market Structure (BOS/ChoCH), Fibonacci OTE 0.618–0.786, Order Block และ FVG
บอทรันบน GitHub ให้อัตโนมัติทุก 10 นาที ช่วงจันทร์–ศุกร์ เครื่องของคุณไม่ต้องเปิด

- **หน้ารายงาน:** `https://<ชื่อผู้ใช้ GitHub>.github.io/gold-bot/` (แผนรายวัน) และ `.../week.html` (แผนรายสัปดาห์) เปิดได้ทุกเครื่องและทุกมือถือ หน้ารีเฟรชเองทุก 5 นาที
- **LINE:** แจ้งเตือนเฉพาะตอนที่สถานะเปลี่ยน เช่น จาก WAIT เป็น PENDING BUY

---

## ขั้นที่ 1 — ขอ API key จาก Twelve Data (ฟรี)
1. สมัครที่ https://twelvedata.com/register (ไม่ต้องใช้บัตรเครดิต)
2. เข้าหน้า Dashboard → **API Keys** → คัดลอก key เก็บไว้

## ขั้นที่ 2 — สร้างโปรเจกต์บน GitHub
1. สมัครหรือล็อกอินที่ https://github.com
2. มุมขวาบน กด **+** → **New repository**
   - Repository name: `gold-bot`
   - เลือก **Public** (ถ้าเลือก Private นาทีรันฟรีจะไม่พอสำหรับรันทุก 10 นาที)
   - กด **Create repository**
3. กดลิงก์ **uploading an existing file** แล้วลากไฟล์ `gold_bot.py`, `requirements.txt`, `README.md` ใส่ลงไป → กด **Commit changes**
4. สร้างไฟล์ตั้งเวลา: กด **Add file** → **Create new file**
   - ช่องชื่อไฟล์ พิมพ์ `.github/workflows/gold.yml` ให้ครบทั้งบรรทัด (พิมพ์ `/` แล้วเว็บจะแยกเป็นโฟลเดอร์ให้เอง)
   - เปิดไฟล์ `gold.yml` ที่ได้มาด้วย Notepad แล้วคัดลอกเนื้อหาทั้งหมดมาวาง
   - กด **Commit changes**

## ขั้นที่ 3 — ใส่ API key แบบเป็นความลับ
**Settings** (แท็บบนสุดของโปรเจกต์) → **Secrets and variables** → **Actions** → **New repository secret**

| Name | Secret | จำเป็นไหม |
|---|---|---|
| `TWELVE_API_KEY` | key จากขั้นที่ 1 | ต้องใส่ |
| `LINE_TOKEN` | Channel access token (ขั้นที่ 6) | ใส่ถ้าต้องการแจ้งเตือน LINE |
| `LINE_USER_ID` | Your user ID (ขั้นที่ 6) | ใส่ถ้าต้องการแจ้งเตือน LINE |

ค่าที่ใส่ในส่วนนี้ คนอื่นมองไม่เห็นแม้โปรเจกต์จะเป็น Public

## ขั้นที่ 4 — เปิดหน้ารายงาน (GitHub Pages)
**Settings** → **Pages** → ในส่วน **Build and deployment** ช่อง **Source** เลือก **GitHub Actions**

## ขั้นที่ 5 — รันครั้งแรก
1. แท็บ **Actions** → ถ้ามีปุ่มให้เปิดใช้งาน กดยืนยัน
2. เมนูซ้ายเลือก **Gold Structure Bot** → กด **Run workflow** → **Run workflow**
3. รอประมาณ 2–3 นาที (รอบแรกและรอบต้นชั่วโมงจะรอเพิ่ม 1 นาที เพื่อไม่ให้เกินโควตาของ Twelve Data)
4. ขึ้นเครื่องหมายถูกสีเขียว → เปิด `https://<ชื่อผู้ใช้>.github.io/gold-bot/`

หลังจากนี้บอทจะรันเองทุก 10 นาที

## ขั้นที่ 6 — แจ้งเตือน LINE (ไม่บังคับ)
1. สร้าง LINE Official Account ที่ https://manager.line.biz (ฟรี)
2. ในหน้า Official Account: **Settings** → **Messaging API** → **Enable Messaging API** → เลือกหรือสร้าง Provider
3. เข้า https://developers.line.biz/console → เลือก Channel ที่เพิ่งสร้าง
   - แท็บ **Basic settings** → เลื่อนลงไปคัดลอก **Your user ID** → ใส่เป็น `LINE_USER_ID`
   - แท็บ **Messaging API** → **Channel access token** → กด **Issue** → คัดลอก → ใส่เป็น `LINE_TOKEN`
   - ในแท็บ Messaging API ใช้มือถือสแกน QR code เพื่อเพิ่มบอทเป็นเพื่อน
4. กด Run workflow อีกครั้ง ถ้าตั้งค่าถูก จะได้รับข้อความแรกใน LINE

LINE OA แผนฟรีจำกัดจำนวนข้อความต่อเดือน บอทจึงส่งเฉพาะตอนสถานะเปลี่ยน

---

## การใช้โควตา (แผนฟรี)
| รายการ | ความถี่ | เครดิต Twelve Data ต่อวัน |
|---|---|---|
| 5m / 15m / 1H | ทุก 10 นาที | ~432 |
| 4H / 1D / 1W / 1M / USD-THB | ชั่วโมงละครั้ง | ~120 |
| **รวม** | | **~552 จาก 800** |

## ถ้ามีปัญหา
| อาการ | วิธีแก้ |
|---|---|
| Actions ขึ้นกากบาทสีแดงที่ขั้น Analyze gold | กดเข้าไปดูข้อความ ถ้าขึ้น `Twelve Data: ...apikey...` ให้เช็กว่าตั้งชื่อ secret ว่า `TWELVE_API_KEY` ถูกต้อง และคัดลอก key มาครบ |
| ขั้น deploy ขึ้นกากบาทสีแดง | เช็กว่าตั้ง Pages Source เป็น **GitHub Actions** แล้ว (ขั้นที่ 4) |
| รันไม่ตรงเวลา 10 นาทีพอดี | เป็นปกติของ GitHub ช่วงที่ระบบมีงานเยอะอาจล่าช้า 5–15 นาที |
| บอทหยุดรันเอง | GitHub ปิดการตั้งเวลาอัตโนมัติถ้าโปรเจกต์ไม่มีการแก้ไขเกิน 60 วัน และจะส่งอีเมลแจ้งก่อน เข้าแท็บ Actions แล้วกด Enable workflow |

## หมายเหตุ
- นับสัญญาณจากแท่งที่ปิดแล้วเท่านั้น ราคาล่าสุดอ้างอิงจากแท่ง 5 นาทีที่กำลังวิ่ง
- ราคาทองแท่ง 96.5% เป็นค่าประมาณจาก Spot × USD/THB ไม่ใช่ราคาประกาศของสมาคมค้าทองคำ
- รันบนเครื่องตัวเองได้ด้วย: `python gold_bot.py --source mt5` (Windows + MT5) หรือ `--demo` เพื่อทดสอบด้วยข้อมูลจำลอง
- บอทนี้เป็นเครื่องมือช่วยวิเคราะห์ ไม่รับประกันผลกำไร ควรจำกัดความเสี่ยงต่อไม้ไว้ที่ 1–2% ของพอร์ต
