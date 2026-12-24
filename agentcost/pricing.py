"""Load and validate prices.json, and compute the cost of one call."""
import json
import os

DEFAULT_PRICES_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "prices.json"
)

REQUIRED_MODEL_FIELDS = (
    "input",
    "output",
    "cache_write_multiplier",
    "cache_read_multiplier",
)


class PricingError(ValueError):
    """Raised when prices.json is missing fields or has bad values."""


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_prices(doc):
    if not isinstance(doc, dict):
        raise PricingError("prices must be a JSON object")
    for key in ("source", "as_of", "models"):
        if key not in doc:
            raise PricingError("prices missing required key: " + key)
    if not isinstance(doc["models"], dict) or not doc["models"]:
        raise PricingError("prices.models must be a non-empty object")
    bd = doc.get("batch_discount", 0.5)
    if not _is_number(bd) or not 0 <= bd < 1:
        raise PricingError("batch_discount must be a number in [0, 1)")
    for name, m in doc["models"].items():
        if not isinstance(m, dict):
            raise PricingError("model %s must be an object" % name)
        for f in REQUIRED_MODEL_FIELDS:
            if f not in m:
                raise PricingError("model %s missing field %s" % (name, f))
            if not _is_number(m[f]) or m[f] < 0:
                raise PricingError("model %s field %s must be a number >= 0" % (name, f))
    return doc


def load_prices(path=None):
    path = path or DEFAULT_PRICES_PATH
    with open(path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    return validate_prices(doc)


def batch_discount(prices):
    return prices.get("batch_discount", 0.5)


def call_cost(model_prices, input_tokens, output_tokens, cache_read, cache_write):
    """USD cost of one call. model_prices is one entry of prices['models']."""
    inp = model_prices["input"]
    return (
        input_tokens * inp
        + output_tokens * model_prices["output"]
        + cache_write * inp * model_prices["cache_write_multiplier"]
        + cache_read * inp * model_prices["cache_read_multiplier"]
    ) / 1e6


def priced_models(prices):
    """Model ids usable as what-if targets (placeholders excluded), sorted."""
    return sorted(k for k, v in prices["models"].items() if not v.get("placeholder"))
