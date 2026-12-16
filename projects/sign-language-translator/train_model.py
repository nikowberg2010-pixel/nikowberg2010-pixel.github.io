"""Train a classifier on landmark samples collected with collect_samples.py.

Usage: python train_model.py [samples.csv] [random_forest|knn]
Needs: pip install scikit-learn numpy
Saves model.pkl and prints test accuracy plus a per label report.
Aim for at least 50 samples per label, from different angles and lighting.
"""
import csv
import pickle
import sys


def load(path):
    X, y = [], []
    with open(path) as f:
        for row in csv.DictReader(f):
            y.append(row["label"])
            X.append([float(row[f"f{i}"]) for i in range(63)])
    return X, y


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "samples.csv"
    kind = sys.argv[2] if len(sys.argv) > 2 else "random_forest"
    X, y = load(path)
    labels = sorted(set(y))
    print(f"{len(X)} samples, labels: {', '.join(labels)}")
    if len(X) < 20 or len(labels) < 2:
        print("Collect more samples first, at least 2 labels.")
        return
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.model_selection import train_test_split
    from sklearn.metrics import accuracy_score, classification_report

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=y)
    if kind == "knn":
        model = KNeighborsClassifier(n_neighbors=5)
    else:
        model = RandomForestClassifier(n_estimators=300, random_state=42)
    model.fit(X_train, y_train)
    pred = model.predict(X_test)
    print(f"Test accuracy: {accuracy_score(y_test, pred):.3f}")
    print(classification_report(y_test, pred, zero_division=0))
    # Retrain on everything for the saved model.
    model.fit(X, y)
    with open("model.pkl", "wb") as f:
        pickle.dump({"model": model, "labels": labels, "kind": kind}, f)
    print("Saved model.pkl")


if __name__ == "__main__":
    main()
