function solution(line) {
    const words = new Set();
    for (let word of line.split(" ")) {
        words.add(word);
        word = word.toLowerCase().replace(/[.]$/, "");
    }
    return words.size;
}
