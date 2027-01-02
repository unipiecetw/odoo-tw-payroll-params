# 公開資料：辦公日曆、稅務期限、郵遞區號、稅籍登記

這份說明放在 `docs/`，等和薪資參數分支合併後，再把下面四個檔案併進 README 的檔案表：

| 檔案 | 內容 | 狀態 |
|---|---|---|
| `tw_calendar.json` | 政府行政機關辦公日曆（放假日、補假、補行上班） | 2027 年已與人事總處公告核對 |
| `tw_tax_calendar.json` | 營業稅、扣繳、營所稅的申報與繳納期限（遇假日順延） | 2027 年已產生，依辦公日曆計算 |
| `tw_postal_codes.json` | 3 碼郵遞區號與縣市、行政區、英文名 | 已產生，371 筆，資料日期 2020-06-12（郵政檔案的產生日） |
| （不放檔案） | 全國營業（稅籍）登記：統編查公司名稱、地址 | 提供轉檔與查詢工具 |

共同原則和 README 相同：只放政府或公開機構已公開的資料、註明來源與資料日期；Odoo 先顯示差異、經負責人確認才寫入；檔名固定。每個檔案都有 `check`、`diff`、`build`、`sign` 指令，用法寫在各工具開頭。`python3 -m unittest discover -s tools` 會一併檢查程式庫裡的這幾個檔案，所以不必改 `.github/workflows/validate.yml`。

---

## 辦公日曆（`tw_calendar.json`）

**來源：** 行政院人事行政總處「[中華民國政府行政機關辦公日曆表](https://data.gov.tw/dataset/14718)」，CSV，每年更新一次（通常 5～7 月公告下一年）。政府資料開放授權條款－第1版。

**格式：** 只列例外日，其他日子依星期判斷（週一到週五上班、週六日放假）。

```json
{"date": "2027-02-09", "kind": "makeup", "name": "春節補假"}
```

| 欄位 | 說明 |
|---|---|
| `kind` | `holiday` 紀念日或節日放假（含落在週末的，方便判斷國定假日加倍工資）；`makeup` 補假，必須在週一到週五；`workday` 補行上班，必須在週六或週日 |
| `years[].days_off` | 全年放假天數。檢查工具會用「週末天數＋平日放假－補行上班」重算，對不上就拒絕 |
| `years[].status` | `official`：由官方 CSV 產生，或已和人事總處公告逐日核對；`unverified`：人工整理，尚未核對 |

**2027 年現況：** 已和人事總處公告的「[中華民國一百一十六年政府行政機關辦公日曆表](https://www.dgpa.gov.tw/information?uid=30&pid=12982)」（行政院 115 年 5 月 21 日院授人培字第1153026132號函核定）逐日對照，並和同日的[新聞稿](https://www.dgpa.gov.tw/information?uid=82&pid=12983)一致：放假 121 日、9 個連假、沒有補行上班日，12/31 補 117 年元旦的假。人事總處網站不允許程式直接下載 CSV，所以是用瀏覽器打開公告頁，看官方日曆表圖檔核對。

**更新（每年 5～7 月公告次年）：**

1. 從資料集頁面下載當年度 CSV（`116年中華民國政府行政機關辦公日曆表_utf8bom.csv`，不要用「Google 行事曆專用」版）。
2. `python3 tools/tw_calendar.py build --csv 下載的.csv --year 2027 --announced 2026-05-21 --date 今天 --previous tw_calendar.json --out 新版.json`
3. `python3 tools/tw_calendar.py diff tw_calendar.json 新版.json`：確認差異後再取代。
4. 取代舊檔後重新產生稅務期限表（見下一節），一起 commit。

> 這是「政府行政機關」的日曆。民間企業依勞動基準法放假，國定假日相同，但補假日可由勞資雙方另行約定；模組應把它當成預設值，允許公司調整。

---

## 稅務期限表（`tw_tax_calendar.json`）

**來源：** 財政部稅務入口網「[現行國稅申報、申請時間及受理單位一覽表](https://www.etax.nat.gov.tw/etwmain/tax-info/understanding/tax-introduction/VPogwlP)」與「[國稅稅務工作行事曆](https://www.etax.nat.gov.tw/etwmain/tax-info/understanding/tax-knowledge/rjG7O2p)」；扣繳稅款每月 10 日前繳清依[所得稅法第 92 條](https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=G0340003&flno=92)。

`rules` 是規則，`deadlines` 是由規則加上辦公日曆算出的每年期限。`check` 會重算一次，和檔案不同就拒絕，所以辦公日曆更新後一定要重新 `build`。

| `code` | 內容 | 期間 |
|---|---|---|
| `vat_return` | 營業稅申報（每二個月一期，申報上一期） | 單月 1～15 日 |
| `withholding_payment` | 扣繳稅款繳納 | 每月 1～10 日 |
| `withholding_statement` | 扣繳憑單、股利憑單申報 | 1 月 1～31 日；1 月有連續 3 天以上國定假日延到 2 月 5 日 |
| `withholding_slip` | 憑單寄發給納稅義務人 | 2 月 10 日前；同上情形延到 2 月 15 日 |
| `cit_final` | 營所稅結算申報及未分配盈餘申報 | 5 月 1～31 日 |
| `cit_provisional` | 營所稅暫繳申報（曆年制） | 9 月 1～30 日 |

**順延規則：** 期限末日遇放假日，順延到下一個上班日；政府公告的補行上班日算上班日，不順延（財政部曾公告「復查申請期間末日遇調整上班日，期間不延長」）。例如 2026 年的結算申報因 5/31 是星期日，延到 6/1。財政部若另行公告延長（例如災害），以公告為準，請在 Odoo 手動調整。

**2027 年：** 22 個期限，其中 9 個順延，例如營業稅 5/15（星期六）延到 5/17、9/15（中秋節）延到 9/16；扣繳憑單 1/31 延到 2/1；憑單寄發 2/10（春節補假）延到 2/11。`years[].calendar_status` 標示所依據的辦公日曆是否已核對，2027 年是 `official`。

**更新：** `python3 tools/tw_tax_calendar.py build --year 2028 --calendar tw_calendar.json --date 今天 --previous tw_tax_calendar.json --out 新版.json`，再用 `diff` 看差異。規則本身改變（修法）時，直接改檔案的 `rules` 後重新 `build`。

---

## 郵遞區號與行政區（`tw_postal_codes.json`）

**來源：** 中華郵政「[縣市鄉鎮中英對照檔](https://data.gov.tw/dataset/5949)」，檔案 `https://www.post.gov.tw/post/download/County_h_10906.xml`（檔內註明產生於 2020-06-12），不定期更新。政府資料開放授權條款－第1版。

```json
{"code": "100", "county": "臺北市", "district": "中正區", "name_en": "Zhongzheng Dist., Taipei City"}
```

- 縣市名稱一律用「臺」。`county` 只接受 22 個直轄市、縣市；東沙群島（817）、南沙群島（819）在來源就列在高雄市下。
- **同一個郵遞區號可以有好幾個行政區**：新竹市東區、北區、香山區都是 300，嘉義市東區、西區都是 600。所以不可重複的是「縣市＋行政區」，郵遞區號只要求由小到大。Odoo 用郵遞區號反查行政區時，要讓使用者在這兩處選一個。
- 來源的「釣魚台」（290）沒有寫縣市，依中華郵政郵遞區號一覽表列在宜蘭縣下，寫成 `宜蘭縣` / `釣魚臺`，`build` 會印出這項整理。
- 行政區消失時 `check --previous` 會失敗，請先確認郵政公告。
- 這個來源沒有經緯度。之前考慮的「3碼郵遞區號與行政區中心點經緯度對照表」（[25489](https://data.gov.tw/dataset/25489)）是 2016 年的檔案，有經緯度但沒有英文名，所以改用較新的中英對照檔。

**這一版怎麼來的（請留意）：** 這台工作機的網路連不到中華郵政和政府資料開放平臺（連線被擋），所以 2027-01-02 是用瀏覽器開啟上面的官方 XML，逐筆讀出 371 筆，重新組成同格式的 XML 再跑 `build` 產生。已核對：每縣市的行政區數（368 個鄉鎮市區，加東沙、南沙、釣魚臺）、中文縣市與英文縣市一致、區／鄉鎮／市與 Dist./Township/City 一致。建議在能下載的電腦上照下面步驟跑一次，`diff` 應該顯示「沒有差異」；若有差異，以官方檔為準。

**產生：**

1. 下載 XML：`https://www.post.gov.tw/post/download/County_h_10906.xml`
2. `python3 tools/tw_postal_codes.py build --xml County_h_10906.xml --date 2020-06-12 --retrieved 今天 --out 新版.json`（`--date` 填檔內的產生日期）
3. `python3 tools/tw_postal_codes.py diff tw_postal_codes.json 新版.json`，確認後覆蓋，再跑 `check`

**3+3 郵遞區號：** 中華郵政沒有把 3+3 全表放上開放資料平台，只提供 Windows 應用程式（RAR 安裝檔）和需要申請的 Web Service（[下載專區](https://www.post.gov.tw/post/internet/Download/index.jsp?ID=220306)），授權聲明是郵政自己的條款，不是政府資料開放授權條款。所以先做 3 碼；要 3+3 時，建議 Odoo 在輸入地址時呼叫郵政的 Web Service（需要公司提出申請），不把全表放進本程式庫。

---

## 全國營業（稅籍）登記（不放檔案，用 `tools/tw_taxreg.py`）

**來源：** 財政部財政資訊中心「[全國營業(稅籍)登記資料集](https://data.gov.tw/dataset/9400)」，每天更新，只含營業中的營業人。下載：`https://eip.fia.gov.tw/data/BGMOPEN1.zip`（或 `.csv`）。政府資料開放授權條款－第1版。

**為什麼不放進程式庫：** 全國營業中的營業人有百萬筆以上，檔案是數百 MB 等級，而且每天變動。放進 git 會超過 GitHub 單檔 100 MB 的限制，每次更新還會讓歷史紀錄暴增。只放客戶的統編則會變成客戶資料，違反本程式庫的原則。

| 做法 | 優點 | 缺點 |
|---|---|---|
| **A. Odoo 自己下載官方壓縮檔，匯入本機資料表（建議）** | 離線可查、含「使用統一發票」與行業別、資料來源單純 | 每次匯入要幾分鐘、占資料庫空間；建議每週或每月更新一次 |
| B. 輸入統編時呼叫經濟部商工登記公示資料 API | 不占空間、即時 | 只有公司與商業登記，沒有「使用統一發票」；依賴外部服務 |
| C. 放進本程式庫 | 和其他檔案一致 | 不可行，原因如上 |

**工具：**

```
python3 tools/tw_taxreg.py vat 22099131                    # 檢查統編檢查碼（2023 年起的新規則也適用）
python3 tools/tw_taxreg.py convert BGMOPEN1.zip --date 今天 --out taxreg.sqlite
python3 tools/tw_taxreg.py lookup taxreg.sqlite 22099131
python3 tools/tw_taxreg.py stats taxreg.sqlite
```

`convert` 會把資料轉成 SQLite 的 `business` 資料表（欄位定義在工具開頭），同時統計格式錯誤、重複與檢查碼不符的筆數。Odoo 模組可以照同樣的欄位對應直接寫進 PostgreSQL：`name` → 公司名稱、`address` → 地址、`vat` → 統一編號、`uses_invoice` → 是否使用統一發票。獨資、合夥商號的名稱可能含負責人姓名，只在 Odoo 內部查詢使用，不要再公開轉載。

> 工具依官方公布的欄位名稱撰寫，並用假資料測試過；我這邊無法下載真正的 BGMOPEN1 檔案，第一次執行時請看一下 `convert` 輸出的統計數字是否合理。

---

## 每月檢查（n8n）

`docs/watch_list.json` 列出 20 個要留意的官方網頁：稅法與統一發票使用辦法、國稅申報期間、辦公日曆、郵遞區號（中英對照檔與下載專區），以及 12 個薪資參數來源（健保署、勞保局、勞動部、賦稅署、扣繳相關法規）。

n8n 工作流程「法規與公開資料異動檢查（每月，未啟用）」每月 1 日 09:20 讀一次，每個網頁只擷取「修正日期」「更新日期」或標題這類固定文字（XML 檔則比對整份內容），和資料表 `public_data_watch` 裡上次的紀錄比較。只有內容改變、讀不到或第一次記錄時，才用客服 Gmail 寄一封 `[監控警報]` 開頭的信到 support@unipiece.info。沒有用到 AI。

- 標為 `payroll` 的網頁有變動時，信裡會提醒可以到 Claude 的排程「法規參數每月檢查」按「立即執行」，讓它核對公告並開 PR。
- 清單改了要同步改 n8n 裡「監看清單」節點。
- 尚未納入：電子發票 MIG 規格（找不到穩定的公告網址，請在電子發票整合服務平台確認後再加入）。
