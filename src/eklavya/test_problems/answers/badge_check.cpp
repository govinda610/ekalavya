#include <bits/stdc++.h>
using namespace std;

bool solution(string& code) {
    if (code.size() != 8) return false;
    for (int i = 0; i < 2; i++) {
        if (code[i] < 'A' || code[i] > 'Z') return false;
    }
    for (int i = 2; i < 8; i++) {
        if (code[i] < '0' || code[i] > '9') return false;
    }
    int sum = 0;
    for (int i = 2; i < 7; i++) sum += code[i] - '0';
    return sum % 10 == code[7] - '0';
}
