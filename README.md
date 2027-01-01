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
