# GitHub Pages 準備說明（尚未公開）

這份資料夾是「香港藝文節目資訊庫」日後放到 GitHub Pages 的準備版。只在本機準備，沒有公開。

## 計劃

- 帳戶：`derekkaiyin-cmd`
- 程式庫：另開一個公開程式庫 `curatorcentral`，不放進私人的 `My-Grokbot`
- 發布方式：GitHub Pages，來源選 GitHub Actions
- 計劃網址：https://derekkaiyin-cmd.github.io/curatorcentral/

## 已準備的內容

| 位置 | 用途 |
| --- | --- |
| `dist-site/` | 訪客看到的網站：`index.html`、`news.html`、每一天的 `news-YYYY-MM-DD.html`、`data/dashboard-data.js`、`data/culture-news.js`、`robots.txt`、`.nojekyll`。公開版頁面已移除 noindex。 |
| `index.html` | 工作用頁面，仍保留 noindex。每日建立 `dist-site/` 時需要它，不會直接發布。 |
| `news.html` | 最新一天的每日文化新聞資訊頁。工作用頁面仍保留 noindex。每日建立 `dist-site/` 時會一併複製。 |
| `news-YYYY-MM-DD.html` | 某一天的文化新聞頁。建立 `dist-site/` 時按 `data/culture-news.js` 的日子自動產生。 |
| `data/dashboard-data.js` | 目前的節目資料。 |
| `data/culture-news.js` | 已保存的每日文化新聞記錄。每一天是一筆獨立記錄。新增日子並重新建立網站後，會自動得到自己的頁面，而 `news.html` 會改為顯示最新一天。 |
| `data/last-good/` | 上次成功下載的開放數據來源檔。下載失敗時沿用。 |
| `data/last-good-page/` | 上一份可用的頁面資料。更新出錯時還原。 |
| `update_dashboard.py` | 下載開放數據並重新產生節目資料。 |
| `scripts/daily_update.sh` | 每日更新：更新資料、出錯時還原、重新建立 `dist-site/`。只更新本機檔案，不上載。 |
| `scripts/build_public.py` | 建立 `dist-site/`。 |
| `scripts/check_site.mjs` | 本機檢查頁面用。 |
| `.github/workflows/update-and-deploy.yml` | GitHub Actions 流程。可以手動執行，也設定每日香港時間 06:15 執行。`main` 上的 `data/culture-news.js` 有新增或更新時，也會自動執行。執行每日更新，資料有變時寫回程式庫，並只把 `dist-site/` 發布到 GitHub Pages。流程自己寫回的提交不會再次啟動發布。 |
| `.gitignore` | 不把本機執行時產生的記錄、鎖定檔和暫存檔放進程式庫。 |

頁首小字仍是「博物志略 ．curatorcentral」，主標題仍是「香港藝文節目資訊庫」。

流程檔只存在本機，不會執行，也不會發布任何東西。放到 GitHub 之後，也要等流程真正在 GitHub 執行，網站才會發布。

## 尚未做的步驟（需要 Derek 同意）

以下全部都還沒有做：

1. 在 `derekkaiyin-cmd` 下新建公開程式庫 `curatorcentral`。
2. 把這個資料夾的檔案上載到該程式庫。
3. 在程式庫設定的 Pages 頁面，把來源設為 GitHub Actions。
4. 在 Actions 頁面手動執行一次「Update and deploy GitHub Pages」，然後打開 https://derekkaiyin-cmd.github.io/curatorcentral/ ，檢查中文、英文、節目連結和文化機構連結。

之後的每日更新由流程內的排程負責，不需要在電腦上安裝 cron。GitHub 的定時工作有時會延遲。公開程式庫如果連續 60 天沒有活動，定時工作會被停用；每日資料有變並寫回程式庫，通常可以保持有活動。

Threads 沒有改動。
