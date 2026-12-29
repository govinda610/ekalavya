#include <bits/stdc++.h>
using namespace std;

long long solution(int minutes, int rate, int cap) {
    if (minutes <= 15) return 0;
    int days = minutes / 1440;
    int rest = minutes % 1440;
    long long full_day = min(cap, 48 * rate);
    long long last_day = min(cap, (rest + 29) / 30 * rate);
    return days * full_day + last_day;
}
