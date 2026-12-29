#include <bits/stdc++.h>
using namespace std;

vector<string> solution(vector<string>& posts, int k) {
    unordered_map<string, int> count;
    for (const string& post : posts) {
        unordered_set<string> tags;
        istringstream input(post);
        string tag;
        while (getline(input, tag, ',')) {
            for (char& c : tag) c = tolower(static_cast<unsigned char>(c));
            tags.insert(tag);
        }
        for (const string& t : tags) count[t]++;
    }

    vector<pair<int, string>> ranked;  // {-posts, tag}
    for (const auto& [tag, posts_with_tag] : count) ranked.push_back({-posts_with_tag, tag});
    sort(ranked.begin(), ranked.end());

    vector<string> top;
    for (int i = 0; i < k && i < (int)ranked.size(); i++) top.push_back(ranked[i].second);
    return top;
}
