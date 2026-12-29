function solution(minutes, rate, cap) {
    if (minutes <= 15) return 0;
    const days = Math.floor(minutes / 1440);
    const rest = minutes % 1440;
    return days * Math.min(cap, 48 * rate) + Math.min(cap, Math.ceil(rest / 30) * rate);
}
