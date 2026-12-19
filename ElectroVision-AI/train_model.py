
import pandas as pd
import joblib

from sklearn.model_selection import train_test_split
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, classification_report

# Load Kaggle Dataset
df = pd.read_csv("dataset.csv")

print("Kaggle Dataset Loaded Successfully!")
print("Total Records:", len(df))

# Input Features
X = df.drop(columns=["ProductID", "PurchaseIntent"])

# Target Output
y = df["PurchaseIntent"]

# Identify categorical columns
categorical_columns = ["ProductCategory", "ProductBrand"]

# Convert categorical data
preprocessor = ColumnTransformer(
    transformers=[
        ("category", OneHotEncoder(handle_unknown="ignore"),
         categorical_columns)
    ],
    remainder="passthrough"
)

# Machine Learning Algorithm
model = Pipeline([
    ("preprocessor", preprocessor),
    ("classifier", RandomForestClassifier(
        n_estimators=100,
        random_state=42
    ))
])

# Split Dataset
X_train, X_test, y_train, y_test = train_test_split(
    X, y,
    test_size=0.2,
    random_state=42,
    stratify=y
)

# Train Model
model.fit(X_train, y_train)

# Test Model
predictions = model.predict(X_test)

accuracy = accuracy_score(y_test, predictions)

print("\nRandom Forest Model Trained Successfully!")
print("Accuracy:", round(accuracy * 100, 2), "%")

print("\nClassification Report:")
print(classification_report(y_test, predictions))

# Save Model
joblib.dump(model, "model.pkl")

print("\nModel Saved Successfully!")
