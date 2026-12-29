#include <bits/stdc++.h>
using namespace std;

string solution(string& text) {
    string result;
    size_t i = 0;
    while (i < text.size()) {
        size_t j = i;
        while (j < text.size() && text[j] == text[i]) j++;
        size_t length = j - i;
        if (length >= 3) {
            result += text[i];
            result += to_string(length);
        } else {
            result.append(length, text[i]);
        }
        i = j;
    }
    return result;
}
