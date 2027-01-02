# Deploying the app

Live at **https://regridiq.streamlit.app**, published from `main`: a push to `main` updates it.

The app runs on Streamlit Community Cloud (free) and keeps saved plans and decisions in a
free PostgreSQL database. It needs no raw data: it runs on the small files steps 1 to 4
wrote to `artifacts/` and `results/`, which are committed.

What the repository already has for this:

- `uv.lock` at the root. Community Cloud looks for it first and installs with uv.
- `packages.txt`: `libgomp1`, the OpenMP library LightGBM needs on Linux.
- `.streamlit/config.toml`: the theme.
- `.streamlit/secrets.toml.example`: the one secret to set.

## 1. A database (Neon, free)

1. Sign in at [neon.tech](https://neon.tech) and create a project.
2. Copy its connection string. It looks like
   `postgresql://user:password@host/dbname?sslmode=require`.

The app creates its tables on first start. Any PostgreSQL host works the same way.

## 2. The app (Streamlit Community Cloud)

1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub, and let it see
   the repository.
2. **Create app**, then **Deploy a public app from GitHub**:
   - Repository: this one. Branch: the branch to publish (`main`).
   - Main file path: `app/streamlit_app.py`.
   - App URL: pick one, such as `regridiq`.
3. **Advanced settings**:
   - Python version: **3.12** (the project needs 3.12; newer versions are refused).
   - Secrets: paste `.streamlit/secrets.toml.example` with your connection string in it.
4. **Deploy**. The first build takes a few minutes.

## 3. Check it

- Every page in the top menu opens without an error.
- On **Restoration plan**, write a name and save a decision; it shows on **Decisions**.
- Reboot the app (its menu, **Reboot app**) and check the decision is still on
  **Decisions**. If it is gone, the database secret is not being read.

**Ask the agent** needs `ANTHROPIC_API_KEY` in the app's secrets. Without it the page says that
it cannot reach Claude, and every other page still works. Anyone with the link can ask it
questions and each one costs money, so set a spending limit on the key first.

## Other ways

- **Docker:** `docker build -t regridiq .`, then
  `docker run -p 8501:8501 -e REGRIDIQ_DATABASE_URL=... regridiq streamlit run app/streamlit_app.py --server.address 0.0.0.0`.
- **Locally, everything together:** `docker compose up --build`.
