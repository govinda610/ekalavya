#include <bits/stdc++.h>
using namespace std;

vector<string> solution(vector<string>& first, vector<string>& second) {
    unordered_set<string> used;
    vector<string> playlist;
    auto take = [&](const vector<string>& songs, size_t i) {
        if (i < songs.size() && used.insert(songs[i]).second) playlist.push_back(songs[i]);
    };
    for (size_t i = 0; i < max(first.size(), second.size()); i++) {
        take(first, i);
        take(second, i);
    }
    return playlist;
}
