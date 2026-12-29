#include <bits/stdc++.h>
using namespace std;

int solution(string& line) {
    stack<pair<char, int>> open;  // {expected closing bracket, position}
    for (int i = 0; i < (int)line.size(); i++) {
        char c = line[i];
        if (c == '(') {
            open.push({')', i});
        } else if (c == '[') {
            open.push({']', i});
        } else if (c == '{') {
            open.push({'}', i});
        } else if (c == ')' || c == ']' || c == '}') {
            if (open.empty() || open.top().first != c) return i;
            open.pop();
        }
    }
    return open.empty() ? -1 : open.top().second;
}
