# Peak Positions

Look up an artist and see where every single and album peaked on the major charts: Billboard (US), UK Official Charts, ARIA (Australia), Oricon / Billboard Japan, Circle (South Korea), Canada, the Billboard Global 200 and more.

- Peaks come from the chart tables on each artist's English Wikipedia discography pages (fetched live in your browser through the Wikipedia API).
- **Track** an artist to save their peaks in your browser; next time, new entries and higher peaks are highlighted.
- **This week** shows the current Billboard Hot 100, Billboard 200, Global 200, Global Excl. US, Canadian Hot 100, UK Official Singles/Albums, ARIA Singles/Albums, Billboard Japan Hot 100, Oricon Singles/Albums, Billboard Global K-Songs and Melon's Global-K artist chart, with tracked artists highlighted.
- Melon's other charts, Genie, Bugs, FLO and VIBE ask automated tools not to fetch their pages (robots.txt), and Circle's site forbids text and data mining, so they aren't collected.
- The weekly charts are collected by `scripts/fetch_charts.py`, which the **Update charts** GitHub Action runs twice a day. It writes `data/charts.json` (latest week) and `data/archive/` (every week collected), and commits only when a chart changes. Run it by hand from the Actions tab with **Run workflow**.
- The site is static: `index.html` plus the data files, served by GitHub Pages.

Wikipedia content is available under CC BY-SA 4.0.
