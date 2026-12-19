"""Evaluate the purchase-prediction model and save charts for the web app.

Run:  python evaluate_model.py
Creates: static/model_metrics.json, static/images/feature_importance.png,
         static/images/confusion_matrix.png
"""
import json
import os
import warnings

import joblib
import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    ConfusionMatrixDisplay, accuracy_score, f1_score,
    precision_score, recall_score, roc_auc_score,
)
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

warnings.filterwarnings("ignore")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CATEGORICAL = ["ProductCategory", "ProductBrand"]
NUMERIC = ["ProductPrice", "CustomerAge", "CustomerGender",
           "PurchaseFrequency", "CustomerSatisfaction"]

df = pd.read_csv(os.path.join(BASE_DIR, "dataset.csv"))
X = df.drop(columns=["ProductID", "PurchaseIntent"])
y = df["PurchaseIntent"]

# Same split as train_model.py so the numbers match
X_train, X_test, y_train, y_test = train_test_split(
    X, y, test_size=0.2, random_state=42, stratify=y
)


def make_pipeline(classifier, scale=False):
    numeric = StandardScaler() if scale else "passthrough"
    pre = ColumnTransformer([
        ("category", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ("numbers", numeric, NUMERIC),
    ])
    return Pipeline([("preprocessor", pre), ("classifier", classifier)])


def score(name, pipe):
    pred = pipe.predict(X_test)
    proba = pipe.predict_proba(X_test)[:, 1]
    cv = cross_val_score(pipe, X, y, cv=5, scoring="accuracy").mean()
    return {
        "name": name,
        "accuracy": round(accuracy_score(y_test, pred) * 100, 2),
        "precision": round(precision_score(y_test, pred) * 100, 2),
        "recall": round(recall_score(y_test, pred) * 100, 2),
        "f1": round(f1_score(y_test, pred) * 100, 2),
        "roc_auc": round(roc_auc_score(y_test, proba) * 100, 2),
        "cv_accuracy": round(cv * 100, 2),
    }


# The model used by the website
saved = joblib.load(os.path.join(BASE_DIR, "model.pkl"))

candidates = {
    "Logistic Regression": make_pipeline(LogisticRegression(max_iter=1000), scale=True),
    "Gradient Boosting": make_pipeline(GradientBoostingClassifier(random_state=42)),
}

results = [score("Random Forest (used in app)", saved)]
for name, pipe in candidates.items():
    pipe.fit(X_train, y_train)
    results.append(score(name, pipe))

# ---- feature importance (group one-hot columns back to the original feature)
names = saved.named_steps["preprocessor"].get_feature_names_out()
importances = saved.named_steps["classifier"].feature_importances_
grouped = {}
for raw_name, value in zip(names, importances):
    clean = raw_name.split("__", 1)[1]
    feature = next((c for c in CATEGORICAL if clean.startswith(c + "_")), clean)
    grouped[feature] = grouped.get(feature, 0) + float(value)

ordered = sorted(grouped.items(), key=lambda item: item[1])

images = os.path.join(BASE_DIR, "static", "images")
os.makedirs(images, exist_ok=True)

fig, ax = plt.subplots(figsize=(7, 4))
palette = ["#6366f1", "#ec4899", "#f59e0b", "#10b981", "#06b6d4", "#8b5cf6", "#ef4444"]
ax.barh([k for k, _ in ordered], [v * 100 for _, v in ordered], color=[palette[i % len(palette)] for i in range(len(ordered))])
ax.set_xlabel("Importance (%)")
ax.set_title("What decides a purchase?")
for spine in ("top", "right"):
    ax.spines[spine].set_visible(False)
fig.tight_layout()
fig.savefig(os.path.join(images, "feature_importance.png"), dpi=150)
plt.close(fig)

fig, ax = plt.subplots(figsize=(4.6, 4))
ConfusionMatrixDisplay.from_estimator(
    saved, X_test, y_test, ax=ax, cmap="PuRd",
    display_labels=["Unlikely", "Likely"], colorbar=False,
)
ax.set_title("Confusion matrix (test data)")
fig.tight_layout()
fig.savefig(os.path.join(images, "confusion_matrix.png"), dpi=150)
plt.close(fig)

payload = {
    "records": int(len(df)),
    "test_records": int(len(X_test)),
    "models": results,
    "feature_importance": [
        {"feature": k, "importance": round(v * 100, 2)}
        for k, v in reversed(ordered)
    ],
}
with open(os.path.join(BASE_DIR, "static", "model_metrics.json"), "w") as f:
    json.dump(payload, f, indent=2)

for row in results:
    print(row)
print("Top features:", payload["feature_importance"][:3])
