#include <bits/stdc++.h>
using namespace std;

int solution(string& line) {
    istringstream input(line);
    unordered_set<string> words;
    string word;
    while (input >> word) {
        while (!word.empty() && string(".,!?").find(word.back()) != string::npos) {
            word.pop_back();
        }
        for (char& c : word) c = tolower(static_cast<unsigned char>(c));
        if (!word.empty()) words.insert(word);
    }
    return words.size();
}
