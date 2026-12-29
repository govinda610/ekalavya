#include <bits/stdc++.h>
using namespace std;

long long evaluate(const string& text, size_t& i);

long long read_value(const string& text, size_t& i) {
    if (text[i] == '(') {
        i++;
        long long inside = evaluate(text, i);
        i++;  // the closing bracket
        return inside;
    }
    long long number = 0;
    while (i < text.size() && isdigit(static_cast<unsigned char>(text[i]))) {
        number = number * 10 + (text[i++] - '0');
    }
    return number;
}

long long read_product(const string& text, size_t& i) {
    long long product = read_value(text, i);
    while (i < text.size() && text[i] == '*') {
        i++;
        product *= read_value(text, i);
    }
    return product;
}

long long evaluate(const string& text, size_t& i) {
    long long sum = read_product(text, i);
    while (i < text.size() && (text[i] == '+' || text[i] == '-')) {
        char sign = text[i++];
        long long term = read_product(text, i);
        sum += sign == '+' ? term : -term;
    }
    return sum;
}

long long solution(string& text) {
    size_t i = 0;
    return evaluate(text, i);
}
