# ZKBioTime Attendance Sync for Odoo 18 Community

Independent integration by Mrjane888. This project is unaffiliated with ZKTeco.

## Overview / ภาพรวม

**ZKBioTime Attendance Sync for Odoo 18 Community** (`zk_biotime_attendance`) imports attendance transactions from ZKBio Time TH 9.0.6 into Odoo `hr.attendance`. The module keeps the raw source punch behind each check-in and check-out for auditability and review, without downloading biometric templates or images. Companion Odoo development tooling: [odoo-dev-mcp](https://github.com/Mrjane888/odoo-dev-mcp).

> โมดูล **ZKBioTime Attendance Sync for Odoo 18 Community** (`zk_biotime_attendance`) สำหรับดึงข้อมูลการสแกนนิ้ว/ใบหน้าจาก ZKBio Time TH 9.0.6 เข้าสู่ระบบลงเวลาทำงาน (`hr.attendance`) ของ Odoo 18 Community โดยเก็บข้อมูลการสแกนดิบ (`biotime.punch`) อ้างอิงไว้เบื้องหลังทุกการเข้า-ออกงานเพื่อตรวจสอบย้อนหลังได้ และไม่มีการดาวน์โหลดข้อมูลชีวมิติหรือรูปภาพจากเครื่องสแกน โปรเจกต์เครื่องมือพัฒนา Odoo ที่ใช้คู่กัน: [odoo-dev-mcp](https://github.com/Mrjane888/odoo-dev-mcp)

## Architecture & Workflow / สถาปัตยกรรมและการทำงาน

```mermaid
flowchart TD
    A[ZKBio Time REST API] --> B[JWT client and pagination]
    B --> C[UTC raw punches]
    C --> D[Order by employee and time]
    D --> E[Attendance with punch references]
    D --> F[Unpaired or rejected punches]
    E --> G[Sync log]
    F --> G
```

## Screenshots / ภาพตัวอย่างการใช้งาน

### 1. BioTime Settings / หน้าตั้งค่าการเชื่อมต่อ
![BioTime Settings](docs/images/biotime_settings.png)

### 2. Odoo Attendances / ข้อมูลการเข้า-ออกงานใน Odoo
![Odoo Attendances](docs/images/biotime_attendances.png)

## Setup / การติดตั้งและตั้งค่า

1. Clone this repository as `zk_biotime_attendance` under an Odoo 18 `custom_addons` directory and install `requests` and `pytz` in the Odoo Python environment.
2. Restart Odoo, enable Developer Mode, update the Apps list, and search for `ZKBioTime` (with the `Apps` filter removed) to install.
3. Open **Attendances → BioTime → Settings**, create one connection per company (HTTPS or loopback HTTP, read-only API account, and server timezone such as `Asia/Bangkok`).
4. In **Employees**, set **BioTime Emp Code** (or **Badge ID** as fallback) — for example, map `DEMO001` to a test employee.
5. Click **Test Connection** to verify authentication, then **Sync Now**. Review **Punches**, **Sync Logs**, and **Attendances** before enabling the 15-minute scheduled action (`ir.cron`).

> 1. คัดลอกโฟลเดอร์ `zk_biotime_attendance` ไปวางใน `custom_addons` ของ Odoo 18 และติดตั้งไลบรารี `requests` กับ `pytz` ใน Python environment ของ Odoo
> 2. รีสตาร์ท Odoo เปิดโหมดนักพัฒนา (Developer Mode) กด **อัปเดตรายการแอป (Update Apps List)** แล้วค้นหา `ZKBioTime` (เอาตัวกรอง `แอป` ออก) เพื่อกดติดตั้ง
> 3. ไปที่เมนู **ระบบลงเวลาทำงาน → BioTime → Settings** สร้างการตั้งค่า 1 รายการต่อบริษัท (แนะนำใช้ HTTPS หรือ `localhost` พร้อมบัญชี API แบบอ่านอย่างเดียว และตั้งค่า Timezone ให้ตรงกับเซิร์ฟเวอร์ เช่น `Asia/Bangkok`)
> 4. ในหน้า **พนักงาน (Employees)** กำหนดรหัส **BioTime Emp Code** (หรือใช้ **Badge ID** แทนได้) ให้ตรงกับรหัสในเครื่องสแกน เช่น `DEMO001`
> 5. กดปุ่ม **Test Connection** เพื่อทดสอบการเชื่อมต่อ แล้วกด **Sync Now** ตรวจสอบข้อมูลใน **Punches**, **Sync Logs** และ **Attendances** ให้เรียบร้อยก่อนเปิดใช้งาน Scheduled Action (ซิงก์อัตโนมัติทุก 15 นาที)

## API, Security & Processing / รายละเอียด API, ความปลอดภัย และตรรกะการประมวลผล

- **Endpoints & Pagination:** The API documentation bundled with TH build 20260605.22282 describes `POST /jwt-api-token-auth/` and `GET /iclock/api/transactions/`. Incoming timestamps are converted once to UTC.
- **Lookback & Idempotency:** The first run fetches 24 hours by default; subsequent runs overlap the previous cursor by the configured lookback window. Failed fetches retain the old cursor. Raw punches are deduplicated per company and terminal.
- **Punch Pairing & Isolation:** Check-in uses `0` and provisional check-out uses `1` (missing states alternate as fallback). Punches within the configured debounce window (default 2 minutes) are ignored. Shifts exceeding `max_shift_hours` (default 16 hours) or orphan check-outs remain `unpaired` without fabricating missing check-outs. Each attendance update runs inside a `savepoint()` so a single validation error never aborts the batch.
- **Credentials Security:** Credentials and JWT cache entries are stored per connection in `ir.config_parameter` (accessible only to privileged administrators) and are never returned to UI forms.

> - **API & เวลา:** อ้างอิงจากเอกสาร API ของ ZKBioTime TH build 20260605.22282 (`POST /jwt-api-token-auth/` และ `GET /iclock/api/transactions/`) โดยแปลงเวลาเป็น **UTC** ที่จุดเดียวก่อนเข้าฐานข้อมูล
> - **Lookback & กันข้อมูลซ้ำ:** การดึงข้อมูลจะดึงย้อนหลังตามช่วง Lookback Window (ค่าเริ่มต้น 24 ชม.) เพื่อรองรับเครื่องที่ออฟไลน์แล้วส่งข้อมูลย้อนหลัง โดยใช้การเช็กซ้ำระดับ Raw Punch และจะไม่ขยับ cursor หากการดึงข้อมูลล้มเหลว
> - **การจับคู่เข้า-ออก & ความทนทาน:** ใช้ `punch_state` จาก API เป็นหลัก (`0` = เข้างาน, `1` = ออกงาน) และใช้การสลับเข้า/ออกเฉพาะกรณีไม่มีค่า state พร้อมระบบ Debounce (ค่าเริ่มต้น 2 นาที) และแยก `savepoint()` ต่อรายการเพื่อไม่ให้ ValidationError ของรายการเดียวทำให้ทั้ง Cron ล้ม
> - **ความปลอดภัยของรหัสผ่าน:** รหัสผ่านและ JWT Token ถูกเก็บใน `ir.config_parameter` ฝั่งเซิร์ฟเวอร์ (จำกัดสิทธิ์เฉพาะผู้ดูแลระบบ) และไม่ส่งค่ากลับไปยังหน้าจอ UI

## Verification / การทดสอบ

Run on an isolated test database with the parent directory in `addons_path`:

```sh
odoo-bin -d zk_test -i zk_biotime_attendance --test-tags=/zk_biotime_attendance --stop-after-init
```

Six Odoo 18 `TransactionCase` tests passed with PostgreSQL 16 and synthetic data (covering UTC conversion, reversed input across midnight, replay/dedup, orphan checkout, debounce, mocked HTTP pagination, malformed rows, missed checkout, and recovery after an ORM constraint).

> ทดสอบด้วย `odoo.tests.TransactionCase` บน Odoo 18 + PostgreSQL 16 ผ่านครบทั้ง 6 เคส (ครอบคลุมการแปลง UTC, กะข้ามคืน, กันข้อมูลซ้ำ, orphan check-out, debounce, mocked HTTP pagination, ข้อมูลไม่สมบูรณ์, ลืมสแกนออก และการกู้คืนเมื่อติด ORM constraint)
