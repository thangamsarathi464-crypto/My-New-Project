# ElectroVision AI

A showroom management system for electronics shops, with an AI model that predicts whether a customer is likely to buy a product.

It is used only by shop staff. Customers never log in.

| Role | Can do |
|------|--------|
| **Shopkeeper** | Record sales, use the purchase prediction and recommendations, see low-stock warnings |
| **Owner** | Everything above, plus add or remove stock, view the stock log, reports, customers, sales analytics and model insights |

## Features

- Sales recording with automatic stock reduction and out-of-stock protection
- Purchase prediction (Random Forest, about 94% accuracy) with probability
- Low-stock warning on the dashboard
- Stock log: who added or removed how much stock, and when
- Model insights page: model comparison, precision, recall, F1, ROC-AUC, feature importance, confusion matrix
- Two roles with hashed passwords, login attempt limit, session timeout
- Clean, responsive interface: one shared layout with a sidebar that adapts to the user's role, works on phones too

## Tech stack

Python, Flask, MySQL, scikit-learn, pandas, Chart.js

## Setup

1. Install Python 3.11+ and MySQL.
2. Install packages:
   ```
   pip install -r requirements.txt
   ```
3. Create the database `electronics_db` and import `database/showroom.sql`
   (your own export), then run `database/stock_log.sql` once.
4. Copy `.env.example` to `.env` and fill in the database details and a secret key.
   Make password hashes with `python make_password.py`.
5. Start the app:
   ```
   python app.py
   ```
6. Open http://127.0.0.1:5000 and sign in.

## Train or re-check the model

```
python train_model.py        # trains and saves model.pkl
python evaluate_model.py     # refreshes the Model insights page
```

## Project structure

```
app.py              routes and login roles
config.py, db.py    settings (from .env) and database connection
train_model.py      model training
evaluate_model.py   metrics and charts
templates/          HTML pages (base.html is the shared layout)
static/css/app.css  design system used by every page
static/             charts and model results
database/           SQL files
```
