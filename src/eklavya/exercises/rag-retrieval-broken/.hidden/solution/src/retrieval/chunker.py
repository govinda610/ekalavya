def chunk_words(text: str, size: int = 8, overlap: int = 3) -> list[str]:
    """Cut `text` into chunks of `size` words; neighbours share `overlap` words."""
    if not 0 <= overlap < size:
        raise ValueError("overlap must be smaller than size")
    words = text.split()
    chunks = []
    start = 0
    while start < len(words):
        chunks.append(" ".join(words[start:start + size]))
        if start + size >= len(words):
            break
        start += size - overlap
    return chunks
