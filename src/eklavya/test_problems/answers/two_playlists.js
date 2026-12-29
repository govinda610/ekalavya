function solution(first, second) {
    const playlist = new Set(); // keeps the order songs were added in
    const turns = Math.max(first.length, second.length);
    for (let i = 0; i < turns; i++) {
        if (i < first.length) playlist.add(first[i]);
        if (i < second.length) playlist.add(second[i]);
    }
    return [...playlist];
}
