#include <bits/stdc++.h>
using namespace std;

vector<int> solution(vector<int>& prices) {
    vector<int> above;
    int lowest = prices[0];
    for (int price : prices) {
        lowest = min(lowest, price);
        above.push_back(price - lowest);
    }
    return above;
}
