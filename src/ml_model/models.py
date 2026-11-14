"""Model pipelines. Every fitted step sits inside the pipeline, so it is fitted
on each fold's training rows only (Lecture 9)."""

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from .folds import CATEGORICAL

SEED = 0

# Fixed before selection; the 2024 selection run may override these.
HGB_DEFAULTS = dict(learning_rate=0.05, max_iter=300, max_leaf_nodes=31,
                    min_samples_leaf=50, l2_regularization=1.0)
LR_DEFAULTS = dict(C=1.0)


def make_lr(columns: list[str], C: float = 1.0):
    """Logistic regression (multinomial when there are more than two classes).

    Categories: one-hot, rare levels (< 20 rows) pooled. Numbers: median
    imputation with a missing-value indicator, then standardisation.
    """
    cat = [c for c in columns if c in CATEGORICAL]
    num = [c for c in columns if c not in CATEGORICAL]
    pre = ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=20), cat),
        ("num", make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                              StandardScaler()), num),
    ])
    return make_pipeline(pre, LogisticRegression(C=C, max_iter=3000))


def make_hgb(learning_rate: float = 0.05, max_iter: int = 300, max_leaf_nodes: int = 31,
             min_samples_leaf: int = 50, l2_regularization: float = 1.0):
    """Gradient-boosted trees: native categories and missing values, no scaling.

    No class weights: we report probabilities, and weighting would distort them.
    Early stopping is off so every fold trains the same model.
    """
    return HistGradientBoostingClassifier(
        learning_rate=learning_rate, max_iter=max_iter, max_leaf_nodes=max_leaf_nodes,
        min_samples_leaf=min_samples_leaf, l2_regularization=l2_regularization,
        categorical_features="from_dtype", early_stopping=False, random_state=SEED,
    )
