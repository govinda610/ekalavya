function solution(text) {
    const stack = [];
    let terms = []; // to be added up at the end of this bracket level
    let sign = "+";
    const put = (value) => {
        if (sign === "*") terms[terms.length - 1] *= value;
        else terms.push(sign === "+" ? value : -value);
    };
    const total = () => terms.reduce((sum, v) => sum + v, 0);
    const isDigit = (c) => c >= "0" && c <= "9";

    for (let i = 0; i < text.length; i++) {
        const c = text[i];
        if (isDigit(c)) {
            let value = Number(c);
            while (i + 1 < text.length && isDigit(text[i + 1])) value = value * 10 + Number(text[++i]);
            put(value);
        } else if (c === "(") {
            stack.push({ terms, sign });
            terms = [];
            sign = "+";
        } else if (c === ")") {
            const value = total();
            ({ terms, sign } = stack.pop());
            put(value);
        } else {
            sign = c;
        }
    }
    return total();
}
