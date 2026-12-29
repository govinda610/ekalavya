function solution(posts, k) {
    const count = new Map();
    for (const post of posts) {
        for (const tag of new Set(post.toLowerCase().split(","))) {
            count.set(tag, (count.get(tag) ?? 0) + 1);
        }
    }
    return [...count.keys()]
        .sort((a, b) => count.get(b) - count.get(a) || (a < b ? -1 : 1))
        .slice(0, k);
}
