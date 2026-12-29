function solution(line) {
    const opener = { ")": "(", "]": "[", "}": "{" };
    const open = []; // positions of brackets not yet closed
    for (let i = 0; i < line.length; i++) {
        const c = line[i];
        if (c === "(" || c === "[" || c === "{") {
            open.push(i);
        } else if (c === ")" || c === "]" || c === "}") {
            if (!open.length || line[open[open.length - 1]] !== opener[c]) return i;
            open.pop();
        }
    }
    return open.length ? open[open.length - 1] : -1;
}
