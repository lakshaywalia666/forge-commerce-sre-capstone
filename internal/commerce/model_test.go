package commerce

import (
	"errors"
	"strings"
	"testing"
)

func TestNormalize(t *testing.T) {
	a := "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
	b := "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
	left, hash, err := Normalize(OrderInput{Items: []ItemInput{{b, 1}, {strings.ToUpper(a), 2}, {a, 3}}})
	if err != nil || len(left.Items) != 2 || left.Items[0] != (ItemInput{a, 5}) {
		t.Fatalf("canonical cart: %+v, %v", left, err)
	}
	_, other, err := Normalize(OrderInput{Items: []ItemInput{{a, 5}, {b, 1}}})
	if err != nil || hash != other {
		t.Fatal("equivalent carts need the same fingerprint")
	}
	for _, input := range []OrderInput{{}, {Items: []ItemInput{{a, 0}}}, {Items: []ItemInput{{a, 101}}}, {Items: []ItemInput{{"bad", 1}}}, {Items: []ItemInput{{a, 60}, {a, 60}}}} {
		if _, _, err := Normalize(input); !errors.Is(err, ErrInvalid) {
			t.Fatalf("accepted invalid cart: %+v", input)
		}
	}
}
