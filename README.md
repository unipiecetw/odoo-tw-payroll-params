# odoo-tw-params：Odoo 使用的台灣公開參數

攲器有限公司（UniPiece）　https://www.unipiece.com.tw

集中存放 Odoo 需要定期更新的台灣公開參數。每種參數各自一個檔案，由各自的 Odoo 模組讀取，互不影響。

| 檔案 | 內容 | 使用的 Odoo 18 模組 | 狀態 |
|---|---|---|---|
| `tw_payroll_params.json` | 薪資法規參數 | `unipiece_payroll_timesheet` | 使用中 |
| `tw_banks.json` | 台灣銀行與分行清單 | `unipiece_tw_bank_list` | 清單已提供，模組測試中 |

共同原則：

- 只放政府或公開機構已公開的資料，並註明來源與資料日期。不放客戶資料、金鑰或公司內部資料。
- Odoo 更新時先顯示差異，經負責人確認後才寫入，不會自動更新。
- 檔名與位置固定，不任意更動，避免已安裝的模組讀不到。

> 本程式庫原名 `odoo-tw-payroll-params`，2027-01-01 改為現在的名稱。請把 Odoo 裡的網址改成新名稱。

---

## 薪資法規參數（`tw_payroll_params.json`）

Odoo 18 模組 **`unipiece_payroll_timesheet`（攲器薪資計算-工時制）** 使用的台灣法規參數：二代健保補充保費費率、基本工資、一般健保費率等。

模組使用者在 Odoo 按【從 GitHub 更新】，會下載本程式庫的 `tw_payroll_params.json`，先顯示與目前數值的差異預覽，**經薪資管理員確認後才寫入**。不會自動更新。

> 數值依健保署、勞動部公告整理，**不是法律或財務意見**，異動時請對照官方公告確認。

### 模組如何使用這些參數

- 每筆參數都有「生效日」。薪資單依**發放日**取用當天已生效的最新一筆，所以法規異動後，已結算的舊薪資單重算不會變。
- 預覽表會標示每筆是「新增」、「變更」、「與手動輸入的數值不同」或「相同」。與手動輸入不同的預設不勾選，避免蓋掉人工修改。
- 下載內容只當 JSON 解析，並逐筆驗證代碼、日期與數值範圍；超出範圍或格式不符，整批拒絕。
- 只接受 `https://raw.githubusercontent.com/…….json` 網址，驗證 TLS 憑證，不跟隨轉址，逾時與大小有上限。
- 若在 Odoo 設定了公開金鑰，必須附上正確的 Ed25519 簽章（`tw_payroll_params.json.sig`），否則整批拒絕。

### 檔案格式

```json
{
  "schema_version": 1,
  "parameters": [
    {"code": "nhi_basic_wage", "effective_date": "2027-01-01", "value": 30000, "note": "基本工資 2027"}
  ]
}
```

| `code` | 意義 | 允許範圍 |
|---|---|---|
| `nhi_supplement_rate` | 二代健保補充保費費率（%） | 0 ～ 10 |
| `nhi_basic_wage` | 基本工資（兼職薪資扣取門檻） | 0 ～ 100,000 |
| `nhi_supplement_cap` | 補充保費單次給付上限（0＝不設上限） | 0 ～ 1,000,000,000 |
| `nhi_general_rate` | 一般健保費率（%） | 0 ～ 15 |
| `nhi_employee_share` | 員工負擔一般健保費比率（%） | 0 ～ 100 |
| `nhi_max_dependents` | 眷屬計算人數上限 | 0 ～ 10 |

- `schema_version` 固定為 `1`；`effective_date` 格式 `YYYY-MM-DD`；`note` 選填，200 字以內。
- 同一個 `code` ＋ 同一個 `effective_date` 不可重複。
- **法規異動時新增一筆新的生效日，不要改舊的那筆。**

### 更新參數

1. 編輯 `tw_payroll_params.json`，在 `parameters` 末尾新增一筆。
2. 檢查格式：`python3 tools/sign.py check tw_payroll_params.json`（預期 `OK: N parameters`）。
3. 若已啟用簽章，須重新簽章，並將 `tw_payroll_params.json.sig` 與 JSON 一起 commit。
4. Commit 後，GitHub Actions（`.github/workflows/validate.yml`）會自動再檢查一次。

---

## 勞健保級距與薪資費率（`tw_payroll_rates.json`、`tw_payroll_brackets.json`）

給薪資模組計算勞保、就保、職災、勞退、健保與扣繳用的參數，分成兩個檔案：

| 檔案 | 內容 |
|---|---|
| `tw_payroll_rates.json` | 單一數值：保險費率、負擔比率、每小時最低工資、扣繳率與門檻 |
| `tw_payroll_brackets.json` | 級距表：勞保、就保、職災、勞退、健保的投保等級 |

> 這兩個檔案是新增的，沒有放進 `tw_payroll_params.json`。目前安裝中的 `unipiece_payroll_timesheet` 會逐筆驗證代碼，遇到不認得的代碼會整批拒絕，所以等模組支援新代碼後再決定是否合併。

共同規則與 `tw_payroll_params.json` 相同：每筆都有生效日，依發放日取用當天已生效的最新一筆；法規異動時**新增一筆新的生效日，不要改舊的那筆**。另外每筆都附 `source`（政府網址、資料日期、依據），`date` 是公告日期；官方檔案沒有公告日期時，是條文修正日期或取得日期，`ref` 會寫明。

### 費率檔格式

```json
{"code": "li_rate", "effective_date": "2027-01-01", "value": 13, "note": "…", "source": {"url": "https://www.bli.gov.tw/0102606.html", "date": "2027-01-02", "ref": "…"}}
```

| `code` | 意義 | 允許範圍 |
|---|---|---|
| `li_rate` | 勞保普通事故保險費率（%，含就保 1%） | 0 ～ 15 |
| `li_employee_share`、`li_employer_share` | 勞保被保險人、投保單位負擔比率（%） | 0 ～ 100 |
| `ei_rate` | 就業保險費率（%） | 0 ～ 5 |
| `ei_employee_share`、`ei_employer_share` | 就保被保險人、投保單位負擔比率（%） | 0 ～ 100 |
| `oai_employer_share` | 職災保險投保單位負擔比率（%）。職災費率依行業別，以繳款單為準，不放在這裡 | 0 ～ 100 |
| `lp_employer_min_rate` | 勞退雇主最低提繳率（%） | 0 ～ 20 |
| `lp_voluntary_max_rate` | 勞退勞工自願提繳上限（%） | 0 ～ 20 |
| `min_wage_hourly` | 每小時最低工資（每月最低工資是 `tw_payroll_params.json` 的 `nhi_basic_wage`） | 0 ～ 2,000 |
| `nhi_employer_share` | 健保第一類受僱者投保單位負擔比率（%） | 0 ～ 100 |
| `nhi_avg_dependents` | 健保投保單位負擔的平均眷口數 | 0 ～ 5 |
| `wt_flat_rate` | 未申報免稅額時，薪資按全月給付總額扣繳率（%） | 0 ～ 30 |
| `wt_nonmonthly_rate` | 兼職所得及非每月給付薪資扣繳率（%） | 0 ～ 30 |
| `wt_monthly_exempt_tax` | 按月給付薪資，每月應扣稅額不超過此數免扣 | 0 ～ 100,000 |
| `wt_start_single` | 扣繳稅額表無配偶及受扶養親屬者的起扣點；兼職及非每月給付未達此數免扣 | 0 ～ 1,000,000 |
| `wt_nonresident_rate` | 非居住者薪資扣繳率（%） | 0 ～ 30 |
| `wt_nonresident_low_rate`、`wt_nonresident_low_multiple` | 非居住者全月薪資在每月最低工資 × 倍數以下時的扣繳率（%）與倍數 | 0 ～ 30、0 ～ 5 |

計算勞保與就保時請注意：

- 適用就保的員工：勞保按 `li_rate − 1`%、就保按 `ei_rate`% **分開計算、各自四捨五入後再相加**，才會和勞保局分擔金額表一致。
- 不適用就保的人（例如雇主本人、外籍移工、65 歲以上）：勞保同樣按 `li_rate − 1`% 計算（行政院 91 年函），不收就保。
- 勞保與就保的投保上限不同（116 年起勞保 45,800、就保 50,600），要各自查級距表。

### 級距檔格式

每張表有代碼、生效日、來源，以及逐級的 `min`（含）、`max`（含）、`insured`（月投保薪資、月提繳工資或月投保金額）：

```json
{"level": 2, "min": 30901, "max": 31800, "insured": 31800}
```

| `code` | 內容 |
|---|---|
| `li_grade` | 勞保投保薪資分級表 |
| `li_grade_trainee`、`li_grade_parttime`、`li_grade_sheltered` | 勞保分級表備註二～四：職訓受訓者、部分工時、庇護性就業身障者（薪資未達最低工資） |
| `ei_grade` | 就業保險投保薪資分級表 |
| `ei_grade_parttime`、`ei_grade_sheltered` | 就保分級表備註二、三 |
| `oai_grade` | 勞工職業災害保險投保薪資分級表 |
| `lp_grade` | 勞工退休金月提繳分級表（另有 `group` 組別） |
| `nhi_grade` | 全民健康保險投保金額分級表（第一類受僱者） |

- 第 1 級的 `min` 是 0，每一級的 `min` 必須是上一級 `max` + 1，中間不能有空隙。
- 一般表的最後一級 `max` 是 `null`，代表「以上」。
- 特殊級距表有 `continues_with`：薪資超過最後一級時，接著查那張表（例如部分工時 → 職訓受訓者 → 一般表）。

### 更新參數

1. 在兩個檔案末尾新增新生效日的那一筆或那一張表，`data_date` 改成取得日期。
2. 檢查：`python3 tools/tw_payroll_tables.py check 檔名 --previous 上一版.json`。已發布的生效日被修改或刪除會失敗。
3. 試查：`python3 tools/tw_payroll_tables.py lookup tw_payroll_brackets.json li_grade 2027-01-31 32000`。
4. 若已啟用簽章：`python3 tools/tw_payroll_tables.py sign 檔名 private.key`，把 `.sig` 一起 commit。
5. GitHub Actions 會再檢查一次，並和上一版比較。

---

## 台灣銀行與分行清單（`tw_banks.json`）

Odoo 18 模組 **`unipiece_tw_bank_list`** 使用的銀行清單：7 碼代號、名稱、地址、電話、是否啟用。模組使用者按【從 GitHub 更新】後，會先看到差異，**經會計管理員確認後才寫入**，不會自動更新，也不會刪除銀行或更動銀行帳號。

### 資料來源與授權

| 提供機關 | 資料 | 用來填 |
|---|---|---|
| 中央銀行／財金資訊股份有限公司 | [「總分支機構位置」查詢一覽表](https://data.gov.tw/dataset/24323) | 代號、名稱、地址、是否啟用 |
| 金融監督管理委員會銀行局 | [金融機構基本資料查詢](https://www.banking.gov.tw/ch/home.jsp?id=60&parentpath=0,4)（機構代號檔、裁撤機構） | 電話、裁撤紀錄 |

> 此開放資料依[政府資料開放授權條款－第1版](https://data.gov.tw/license)（Open Government Data License）進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。

本清單是攲器整理後的資料，不代表上述機關的認可或保證。取得日期寫在檔案的 `data_date` 與 `sources`。轉載時請保留來源標示。

### 檔案格式

```json
{"code": "0041654", "name": "臺灣銀行文山分行", "address": "台北市文山區羅斯福路六段218號", "phone": "02-86633456", "active": true}
```

| 欄位 | 說明 |
|---|---|
| `code` | 7 位數字的文字，前 3 碼是銀行，後 4 碼是分行。前面的 0 不可省略 |
| `name`、`address` | 依官方資料，全形數字改為半形 |
| `phone` | 區碼-號碼。官方名單沒有電話就留空白，例如多數農會與漁會 |
| `active` | `false` 表示已裁撤，或客戶已移撥到其他分行 |

- 每筆一行，依代號排列。已裁撤的分行改成 `"active": false`，**不刪除**；裁撤分行可能沒有地址和電話。
- 臺灣新光（103）與京城（054）在銀行局名單已列裁撤，但財金公司仍列為可用，所以目前保持啟用，以財金公司為準。
- 不收負責人姓名、國外分支機構，以及不在財金公司清單上的機構。

### 每月更新

1. 從上面兩個網站下載最新檔案。
2. 重新整理：`python3 tools/tw_banks.py build --fisc R2_Location.csv --fsc bankno.xls --fsc-closed bnx.xls --date 取得日期 --previous tw_banks.json --out 新版.json`
3. 看差異並確認：`python3 tools/tw_banks.py diff tw_banks.json 新版.json`
4. 取代舊檔後檢查：`python3 tools/tw_banks.py check tw_banks.json`
5. 若已啟用簽章：`python3 tools/tw_banks.py sign tw_banks.json private.key`，並把 `tw_banks.json.sig` 一起 commit。

GitHub Actions 會再檢查一次，並和上一版比較。代號格式不對或重複、名稱空白、有多餘欄位、刪除分行，或筆數減少超過 5%，都會失敗。
