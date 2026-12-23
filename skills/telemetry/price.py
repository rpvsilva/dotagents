"""Tokens by model to USD at pricing.json's prices, naming what has no price. Imported by the other telemetry scripts."""
import re

TOKEN_KINDS = ("input", "output", "cacheRead", "cacheWrite5m", "cacheWrite1h")


def model_name(model):
    """The model's name without a provider prefix (`us.anthropic.`), a `[1m]` tag, a `-v1:0` suffix or a date."""
    name = model.rsplit("/", 1)[-1]
    name = re.sub(r"^(?:[a-z-]+\.)?(?:anthropic|openai)\.", "", name).replace("[1m]", "")
    name = re.sub(r"-v\d+:\d+$", "", name)
    return re.sub(r"[-@](?:\d{8}|\d{4}-\d{2}-\d{2})$", "", name)


def _complete(row):
    """Whether a row prices every kind of token."""
    return isinstance(row, dict) and all(
        isinstance(row.get(kind), (int, float)) and not isinstance(row.get(kind), bool) for kind in TOKEN_KINDS)


def match(model, pricing):
    """The name of the row that prices this model, or None. A row missing a kind prices nothing."""
    for name in (model, model_name(model)):
        if _complete(pricing["models"].get(name)):
            return name
    return None


def _usd(tokens, row):
    return sum(tokens[kind] * row[kind] for kind in TOKEN_KINDS) / 1_000_000


def price(tokens_by_model, pricing):
    """{"usd", "estimated", "unpriced": [{"what": model, "usd"}]} for these tokens.

    A model with tokens and no price counts at the dearest priced model among those given (the one that makes its
    tokens cost most), else the dearest in the table. With no price anywhere, its usd and the total are None.
    """
    rows = {model: match(model, pricing) for model in tokens_by_model}
    stand_ins = [pricing["models"][name] for name in rows.values() if name]
    stand_ins = stand_ins or [row for row in pricing["models"].values() if _complete(row)]
    total, unpriced = 0.0, []
    for model, tokens in tokens_by_model.items():
        if rows[model]:
            total += _usd(tokens, pricing["models"][rows[model]])
        elif any(tokens[kind] for kind in TOKEN_KINDS):
            usd = max((_usd(tokens, row) for row in stand_ins), default=None)
            unpriced.append({"what": model, "usd": usd})
            total = None if total is None or usd is None else total + usd
    return {"usd": total, "estimated": bool(unpriced), "unpriced": unpriced}
