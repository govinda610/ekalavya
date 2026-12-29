function solution(row, groups) {
    for (const g of groups) {
        const at = row.indexOf(".".repeat(g));
        if (at >= 0) row = row.slice(0, at) + "#".repeat(g) + row.slice(at + g);
    }
    return row;
}
