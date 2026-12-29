function solution(versions) {
    const parsed = versions.map((name) => ({ name, numbers: name.split(".").map(Number) }));
    const compare = (a, b) => {
        const length = Math.max(a.numbers.length, b.numbers.length);
        for (let i = 0; i < length; i++) {
            const difference = (a.numbers[i] ?? 0) - (b.numbers[i] ?? 0);
            if (difference !== 0) return difference;
        }
        return 0; // sort() is stable, so equal versions keep their order
    };
    return parsed.sort(compare).map((version) => version.name);
}
