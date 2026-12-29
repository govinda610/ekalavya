function solution(line) {
    const words = new Set();
    for (const word of line.toLowerCase().split(" ")) {
        let end = word.length;
        while (end > 0 && ".,!?".includes(word[end - 1])) end--;
        if (end > 0) words.add(word.slice(0, end));
    }
    return words.size;
}
