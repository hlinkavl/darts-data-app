"""Parse knockout draws from Wikipedia wikitext ({{#invoke:Bracket|NTeamBracket}} / {{NTeamBracket}} templates).

Supports draws of 2^n players without byes (World Championship since 2026: 8 sections of 16 + finals of 8;
other knockout majors in one or more blocks; Players Championship Finals: 4 sections of 16 that repeat the
quarter-finals of the finals bracket). Each round carries its format ("best of 7 sets" -> first to 4
sets) and, once played, the score, the 3-dart averages and the winner.
"""

import html
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

MIN_DRAW_SIZE = 16  # smaller brackets (e.g. only semi-finals and final) are not a tournament draw
BLOCK_START = re.compile(r"\{\{\s*(?:#invoke:\s*[Bb]racket\s*\|\s*)?(\d+)TeamBracket(-Byes)?\s*\|")
FORMAT = re.compile(r"best of (\d+) (sets|legs)", re.I)
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]
DAY_MONTH = re.compile(r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")", re.I)


@dataclass
class Match:
    slot: int                      # position within the round, 0-based, in draw order
    player_a: str | None
    player_b: str | None
    seed_a: str | None = None
    seed_b: str | None = None
    score_a: int | None = None
    score_b: int | None = None
    avg_a: float | None = None
    avg_b: float | None = None
    bold_a: bool = False           # Wikipedia marks the winner in bold (b=1), also for walkovers
    bold_b: bool = False
    walkover: bool = False         # advanced without playing: counts in the draw, not in backtests

    @property
    def winner(self) -> str | None:
        if self.score_a is not None and self.score_b is not None and self.score_a != self.score_b:
            return self.player_a if self.score_a > self.score_b else self.player_b
        if self.bold_a != self.bold_b:
            return self.player_a if self.bold_a else self.player_b
        return None


@dataclass
class Round:
    name: str
    first_to: int | None
    unit: str | None
    matches: list[Match] = field(default_factory=list)
    last_day: tuple[int, int] | None = None   # (day, month) of the round's last day, from the header

    def date_in(self, start: date | None, end: date | None) -> date | None:
        """The round's last day, with the year taken from the event dates (an event may span New Year)."""
        if not self.last_day or not (start or end):
            return None
        day, month = self.last_day
        for year in sorted({d.year for d in (start, end) if d}):
            try:
                d = date(year, month, day)
            except ValueError:
                continue
            if (not start or (d - start).days >= -3) and (not end or (d - end).days <= 3):
                return d
        return None


@dataclass
class Draw:
    title: str
    rounds: list[Round]

    @property
    def players(self) -> list[str | None]:
        """First-round slots in draw order."""
        return [p for m in self.rounds[0].matches for p in (m.player_a, m.player_b)]


def _block_text(wikitext: str, start: int) -> str:
    """Text of the template starting at `start`, up to its matching closing braces."""
    depth, i = 0, start
    while i < len(wikitext) - 1:
        two = wikitext[i:i + 2]
        if two == "{{":
            depth += 1
            i += 2
        elif two == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                return wikitext[start:i]
        else:
            i += 1
    return wikitext[start:]


def _params(block: str) -> dict[str, str]:
    """Top-level |key = value parameters of a template (nested templates kept intact)."""
    params, depth, key, buf = {}, 0, None, []
    body = block[2:-2]
    i = 0
    parts, current = [], []
    while i < len(body):
        two = body[i:i + 2]
        if two in ("{{", "[["):
            depth += 1
            current.append(two)
            i += 2
            continue
        if two in ("}}", "]]"):
            depth -= 1
            current.append(two)
            i += 2
            continue
        if body[i] == "|" and depth == 0:
            parts.append("".join(current))
            current = []
        else:
            current.append(body[i])
        i += 1
    parts.append("".join(current))
    for part in parts[1:]:
        if "=" in part:
            key, value = part.split("=", 1)
            params[key.strip()] = value.strip()
    return params


def _clean(text: str) -> str:
    text = re.sub(r"<ref[^>]*/>|<ref.*?</ref>", "", text, flags=re.S)
    text = re.sub(r"\{\{\s*nowrap\s*\|\s*(?:1=)?", "", text).replace("}}", "")
    text = html.unescape(re.sub(r"<[^>]+>", " ", text)).replace("\xa0", " ")  # &nbsp; marks an empty seed cell
    return re.sub(r"\s+", " ", text.replace("'''", "").replace("''", "")).strip()


def is_bold(value: str) -> bool:
    return bool(re.search(r"\|\s*b\s*=\s*1|'''", value or ""))


def parse_team(value: str) -> tuple[str | None, float | None]:
    """Player name and (if present) 3-dart average from a bracket team cell."""
    if not value or value.strip() in ("", "&nbsp;"):
        return None, None
    # {{#invoke:DartsRankings|PDCFlag|Name|avg=..}} or {{PDCFlag|Name|txt=(4)|avg=..}}. Named parameters are not
    # the name (before a match is played editors may pre-fill only the flag, {{PDCFlag|flag=NED}}, when both
    # possible winners share a country), except txt= holding a name when there is no positional one.
    # a piped wiki link inside the template ([[Page|Name]]) would split its parameters: keep the shown name only
    m = re.search(r"PDCFlag((?:\s*\|[^|}]*)*)\}\}", re.sub(r"\[\[[^|\]]*\|([^\]]+)\]\]", r"[[\1]]", value))
    if m:
        args = [a.strip() for a in m.group(1).split("|")[1:]]
        positional = [a for a in args if "=" not in a]
        named = dict(a.split("=", 1) for a in args if "=" in a)
        avg = re.match(r"\d+(?:\.\d+)?", named.get("avg", "").strip())
        # a positional name may be a wiki link ({{PDCFlag|[[Archie Self]]|...}}): keep its text
        name = _clean(re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", positional[0])) if positional else ""
        name = name or None
        # With no positional name, txt= may hold it ({{PDCFlag|txt=Dawid Herberg|flag=POL}}, a player without a
        # flag entry of his own); a txt= that is a seed note such as "(4)" is not a name.
        txt = _clean(re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", named.get("txt", "")))
        if not name and re.search(r"[^\W\d_]{2}", txt) and not txt.startswith("("):
            name = txt
        return name, (float(avg.group()) if avg else None)
    avg = re.search(r"\(?\s*(\d{2,3}\.\d{1,2})\s*\)?", re.sub(r"\[\[[^\]]*\]\]", "", value))
    link = re.search(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", value)
    name = link.group(1) if link else _clean(re.sub(r"\{\{[^{}]*\}\}", "", value))
    name = re.sub(r"\s*\(darts player\)", "", name).strip()
    return (name or None), (float(avg.group(1)) if avg else None)


def _score(value: str | None) -> int | None:
    m = re.search(r"\d+", _clean(value or ""))
    return int(m.group()) if m else None


def parse_blocks(wikitext: str) -> list[dict]:
    """Every bracket template with its nearest heading, size and rounds."""
    blocks = []
    for m in BLOCK_START.finditer(wikitext):
        if m.group(2):  # -Byes brackets (96-player format, World Championship until 2025) are not supported yet
            blocks.append({"heading": "", "size": int(m.group(1)), "rounds": [], "byes": True})
            continue
        text = _block_text(wikitext, m.start())
        params = _params(text)
        size = int(m.group(1))
        # Rounds actually filled in: a section bracket may stop early (e.g. 16 players -> 2 qualifiers).
        n_rounds = max([r for r in range(1, size.bit_length())
                        if any(k.startswith(f"RD{r}-team") and v.strip() for k, v in params.items())] or [0])
        headings = re.findall(r"\n(={2,4})\s*([^=\n]+?)\s*\1", wikitext[:m.start()])
        rounds = []
        for r in range(1, n_rounds + 1):
            header = _clean(params.get(f"RD{r}", f"Round {r}"))
            fmt = FORMAT.search(header)
            name = re.split(r"\(best of|\d{1,2}[–-]\d{1,2} \w+|\d{1,2} \w+$", header)[0].strip() or f"Round {r}"
            days = DAY_MONTH.findall(header)
            rnd = Round(name=name, first_to=(int(fmt.group(1)) + 1) // 2 if fmt else None,
                        unit=fmt.group(2).lower() if fmt else None,
                        last_day=(int(days[-1][0]), MONTHS.index(days[-1][1].lower()) + 1) if days else None)
            n_matches = size >> r
            for k in range(n_matches):
                a, b = 2 * k + 1, 2 * k + 2

                def get(kind, idx):
                    return params.get(f"RD{r}-{kind}{idx:02d}", params.get(f"RD{r}-{kind}{idx}"))

                pa, avg_a = parse_team(get("team", a) or "")
                pb, avg_b = parse_team(get("team", b) or "")
                scores = (get("score", a) or "") + (get("score", b) or "")
                rnd.matches.append(Match(
                    slot=k, player_a=pa, player_b=pb,
                    seed_a=_clean(get("seed", a) or "") or None, seed_b=_clean(get("seed", b) or "") or None,
                    score_a=_score(get("score", a)), score_b=_score(get("score", b)), avg_a=avg_a, avg_b=avg_b,
                    bold_a=is_bold(get("team", a)), bold_b=is_bold(get("team", b)),
                    walkover="w/o" in scores.lower() or "walkover" in scores.lower(),
                ))
            rounds.append(rnd)
        blocks.append({"heading": headings[-1][1] if headings else "", "size": size, "rounds": rounds, "byes": False})
    return blocks


FINAL_ROUND_NAMES = ["Quarter-finals", "Semi-finals", "Final"]


def _missing_finals(sections: list[dict], wikitext: str) -> list[dict]:
    """The finals bracket for sections that each end with one winner (2, 4 or 8 sections), when the page has none
    yet: section 1's winner meets section 2's, 3 meets 4, and so on (as in the finals bracket the page adds later).
    Players appear once the sections are decided. Formats from a format table row ("Quarter-finals || 9 || 5"),
    else unknown (a typical match). [] if the sections do not fit."""
    n = len(sections)
    if n < 2 or n & (n - 1) or n > 8 or len({(s["size"], len(s["rounds"])) for s in sections}) != 1:
        return []
    if any(len(s["rounds"][-1].matches) != 1 for s in sections):
        return []
    unit = re.search(r"Best of \((sets|legs)\)", wikitext, re.I)
    rounds = []
    for r, name in enumerate(FINAL_ROUND_NAMES[-(n.bit_length() - 1):]):
        best_of = re.search(rf"\|\s*{re.escape(name)}\s*\|\|\s*(\d+)", wikitext)
        rnd = Round(name, (int(best_of.group(1)) + 1) // 2 if best_of and unit else None,
                    unit.group(1).lower() if best_of and unit else None)
        for k in range(n >> (r + 1)):
            a = b = None
            if r == 0:
                a, b = (sections[2 * k]["rounds"][-1].matches[0].winner,
                        sections[2 * k + 1]["rounds"][-1].matches[0].winner)
            rnd.matches.append(Match(slot=k, player_a=a, player_b=b))
        rounds.append(rnd)
    return [{"heading": "Finals", "size": n, "rounds": rounds, "byes": False}]


def build_draw(title: str, wikitext: str) -> Draw | None:
    """Combine section brackets and the finals bracket into one draw, or None if no supported draw exists.
    Empty first-round slots (byes) are kept as None; the other player goes through."""
    draw = _build_draw(title, wikitext)
    if draw is not None:
        _align_names(draw.rounds)
    return draw


def _build_draw(title: str, wikitext: str) -> Draw | None:
    blocks = [b for b in parse_blocks(wikitext) if b["byes"] or b["rounds"]]
    if not blocks or any(b["byes"] for b in blocks):
        return None
    if len(blocks) == 1:
        draw = Draw(title, blocks[0]["rounds"])
        return draw if len(draw.players) >= MIN_DRAW_SIZE else None
    finals = [b for b in blocks if b["heading"].lower().startswith("final")]
    sections = [b for b in blocks if b not in finals]
    if not finals and sections:
        # A draw published before its finals bracket (World Championship 2027 in early December): the sections'
        # winners meet in rounds of their own, formats from the page's format table.
        finals = _missing_finals(sections, wikitext)
    if len(finals) != 1 or not sections or len({(s["size"], len(s["rounds"])) for s in sections}) != 1:
        return None  # unexpected layout (e.g. a league); better no draw than a wrong one
    # Some pages (Players Championship Finals) repeat the finals' first rounds as the last rounds of every
    # section; those duplicates are dropped when their round names match the finals' first rounds.
    section_rounds = len(sections[0]["rounds"])
    final_names = [r.name.lower() for r in finals[0]["rounds"]]
    for overlap in range(section_rounds):
        kept = section_rounds - overlap
        tail = [r.name.lower() for r in sections[0]["rounds"][kept:]]
        if tail == final_names[:overlap] and len(sections) * (sections[0]["size"] >> kept) == finals[0]["size"]:
            break
    else:
        return None
    sections = [{**s, "rounds": s["rounds"][:kept]} for s in sections]
    rounds = []
    for r in range(len(sections[0]["rounds"])):
        first = sections[0]["rounds"][r]
        merged = Round(first.name, first.first_to, first.unit, last_day=first.last_day)
        for s in sections:
            merged.matches.extend(s["rounds"][r].matches)
        for k, match in enumerate(merged.matches):
            match.slot = k
        rounds.append(merged)
    return Draw(title, rounds + finals[0]["rounds"])


def _align_names(rounds: list[Round]) -> None:
    """One spelling per player through the draw: a later round may write a name differently ("Rob Owen" in the
    first round, "Robert Owen" in the second, 2027 World Championship). Matches 2k and 2k+1 of a round feed match k
    of the next; a name that is not one of its feeder's two players takes the spelling of the feeder's player with
    the same surname and first initial (left as it is when none or both fit)."""
    def short(name):
        parts = name.split()
        return normalize_name(parts[-1]), normalize_name(parts[0])[:1]

    for prev, rnd in zip(rounds, rounds[1:]):
        for m in rnd.matches:
            for side, k in (("player_a", 2 * m.slot), ("player_b", 2 * m.slot + 1)):
                name = getattr(m, side)
                if not name or k >= len(prev.matches):
                    continue
                feeder = [x for x in (prev.matches[k].player_a, prev.matches[k].player_b) if x]
                if name in feeder:
                    continue
                same = [x for x in feeder if short(x) == short(name)]
                if len(same) == 1:
                    setattr(m, side, same[0])


# Letters Unicode does not decompose into a base letter + accent (NFKD would drop them): Białecki = Bialecki.
SPECIAL_LETTERS = str.maketrans({"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae",
                                 "Æ": "Ae", "œ": "oe", "Œ": "Oe", "ı": "i", "ð": "d", "Ð": "D", "þ": "th", "Þ": "Th"})


def normalize_name(name: str) -> str:
    """Matching key for a player's name across sources: the letters only, lower-case ASCII. Accents, spaces,
    hyphens and apostrophes do not matter ("Michael  Smith", "Chi-Jui Tseng", "O'Sullivan")."""
    ascii_name = unicodedata.normalize("NFKD", (name or "").translate(SPECIAL_LETTERS)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", ascii_name.lower())


def name_index(players, *preferred) -> dict:
    """normalize_name(player_name) -> player_key. The players table has a few people twice under two spellings
    (Heinsøe / Heinsoe); then the key found in the first of the `preferred` key collections wins (the one with data)."""
    rank = {k: tuple(k in p for p in preferred) for k in players["player_key"]}
    rows = sorted(((rank[k], normalize_name(n), k) for k, n in zip(players["player_key"], players["player_name"])
                   if isinstance(n, str) and n), key=lambda r: r[0])
    return {name: key for _, name, key in rows if name}
