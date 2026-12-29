#include <bits/stdc++.h>
using namespace std;

int solution(string& line) {
    set<string> words;
    string word;
    for (char c : line) {
        if (c == ' ') {
            words.insert(word);
            word = "";
        } else if (c != '.') {
            word += c;
        }
    }
    return words.size();
}
