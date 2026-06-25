from app.config import settings

# Ordered from coarsest to finest boundary — stops as soon as a separator
# successfully divides a piece into manageable sub-pieces.
SEPARATORS = ["\n\n---\n\n", "\n\n", "\n", ". ", "! ", "? ", ", ", " "]


def normalize_text(text: str) -> str:
    lines = [line.strip() for line in text.splitlines()]
    lines = [line for line in lines if line]

    # Join PDF line-wrap continuations: if the previous line ends without sentence
    # punctuation and the current line starts with a lowercase letter, the extractor
    # broke a word or sentence at a hard line wrap — rejoin with a space.
    result: list[str] = []
    for line in lines:
        if (result
                and result[-1][-1] not in ".!?:;"
                and line[0].islower()):
            result[-1] += " " + line
        else:
            result.append(line)

    return "\n".join(result)


def _chunk_len(text: str) -> int:
    return len(text)


def _split_by_sep(text: str, sep: str) -> list[str]:
    """
    Split on sep and reattach sep to the end of each piece (except the last).
    This preserves punctuation and whitespace so merging pieces back is lossless.
    """
    parts = text.split(sep)
    result = []
    for i, part in enumerate(parts):
        piece = part if i == len(parts) - 1 else part + sep
        if piece.strip():
            result.append(piece)
    return result


def _merge_pieces(pieces: list[str], chunk_size: int, overlap: int) -> list[str]:
    """
    Merge pieces into chunks of at most chunk_size characters.

    Overlap is piece-aligned: when closing a chunk we carry forward whole
    pieces from its tail (never a raw character slice) so that the next
    chunk always starts at a clean piece boundary — no mid-word/mid-sentence
    cuts.
    """
    chunks: list[str] = []
    buf: list[str] = []
    buf_len = 0

    for piece in pieces:
        plen = _chunk_len(piece)

        if buf_len + plen > chunk_size and buf:
            # --- flush current chunk ---
            merged = "".join(buf).strip()
            if merged:
                chunks.append(merged)

            # --- build overlap from complete tail pieces ---
            carry: list[str] = []
            carry_len = 0
            for p in reversed(buf):
                pl = _chunk_len(p)
                if carry_len + pl <= overlap:
                    carry.insert(0, p)
                    carry_len += pl
                else:
                    break           # adding this piece would exceed overlap budget
            buf = carry
            buf_len = carry_len

        buf.append(piece)
        buf_len += plen

    if buf:
        final = "".join(buf).strip()
        if final:
            chunks.append(final)
    return chunks


def _recursive_split(
    text: str,
    separators: list[str],
    chunk_size: int,
    overlap: int,
) -> list[str]:
    """
    Recursively try separators (coarse → fine) until we can divide the text
    into pieces that fit within chunk_size, then merge with piece-aligned overlap.
    """
    if _chunk_len(text) <= chunk_size:
        return [text]

    if not separators:
        # Absolute last resort: hard character cut with overlap
        step = max(1, chunk_size - overlap)
        return [
            text[i : i + chunk_size].strip()
            for i in range(0, len(text), step)
            if text[i : i + chunk_size].strip()
        ]

    sep, rest_seps = separators[0], separators[1:]
    splits = _split_by_sep(text, sep)

    if len(splits) <= 1:
        # Separator not found or produced only one piece — try the next one
        return _recursive_split(text, rest_seps, chunk_size, overlap)

    # Recursively split any piece that is still too large
    pieces: list[str] = []
    for s in splits:
        if _chunk_len(s) > chunk_size:
            pieces.extend(_recursive_split(s, rest_seps, chunk_size, overlap))
        else:
            pieces.append(s)

    return _merge_pieces(pieces, chunk_size, overlap)


def chunk_text(text: str) -> list[str]:
    text = normalize_text(text)
    if not text:
        return []
    if _chunk_len(text) <= settings.chunk_size:
        return [text]
    return _recursive_split(text, SEPARATORS, settings.chunk_size, settings.chunk_overlap)
