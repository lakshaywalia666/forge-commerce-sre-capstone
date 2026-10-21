package commerce

import (
	"crypto/rand"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"slices"
	"strings"
	"time"
)

var (
	ErrInvalid     = errors.New("invalid order: supply 1-20 items with UUID product IDs and quantities from 1 to 100")
	ErrNotFound    = errors.New("the requested product or order was not found")
	ErrOutOfStock  = errors.New("insufficient available inventory; no stock was reserved")
	ErrKeyConflict = errors.New("this idempotency key belongs to a different order request")
	uuidPattern    = regexp.MustCompile(`^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`)
	keyPattern     = regexp.MustCompile(`^[a-zA-Z0-9_-]{8,128}$`)
)

type Product struct {
	ID             string `json:"id"`
	SKU            string `json:"sku"`
	Name           string `json:"name"`
	UnitPriceMinor int64  `json:"unit_price_minor"`
	Currency       string `json:"currency"`
	Available      int    `json:"available"`
}

type OrderInput struct {
	Items       []ItemInput `json:"items"`
	FakePayment string      `json:"fake_payment,omitempty"`
}
type ItemInput struct {
	ProductID string `json:"product_id"`
	Quantity  int    `json:"quantity"`
}
type OrderItem struct {
	ProductID      string `json:"product_id"`
	SKU            string `json:"sku"`
	Name           string `json:"name"`
	Quantity       int    `json:"quantity"`
	UnitPriceMinor int64  `json:"unit_price_minor"`
	SubtotalMinor  int64  `json:"subtotal_minor"`
}
type Order struct {
	ID         string      `json:"id"`
	Status     string      `json:"status"`
	Currency   string      `json:"currency"`
	TotalMinor int64       `json:"total_minor"`
	CreatedAt  time.Time   `json:"created_at"`
	Items      []OrderItem `json:"items"`
}

// Normalize gives equivalent carts a stable meaning: item order does not matter,
// duplicate product lines are combined, and quantities are bounded after merging.
func Normalize(input OrderInput) (OrderInput, [32]byte, error) {
	if input.FakePayment == "approve" {
		input.FakePayment = ""
	}
	if input.FakePayment != "" && input.FakePayment != "decline" && input.FakePayment != "retry_once" && input.FakePayment != "always_fail" {
		return OrderInput{}, [32]byte{}, ErrInvalid
	}
	if len(input.Items) < 1 || len(input.Items) > 20 {
		return OrderInput{}, [32]byte{}, ErrInvalid
	}
	quantities := map[string]int{}
	for _, item := range input.Items {
		if !uuidPattern.MatchString(item.ProductID) || item.Quantity < 1 || item.Quantity > 100 {
			return OrderInput{}, [32]byte{}, ErrInvalid
		}
		id := strings.ToLower(item.ProductID)
		quantities[id] += item.Quantity
		if quantities[id] > 100 {
			return OrderInput{}, [32]byte{}, ErrInvalid
		}
	}
	ids := make([]string, 0, len(quantities))
	for id := range quantities {
		ids = append(ids, id)
	}
	slices.Sort(ids)
	normalized := OrderInput{Items: make([]ItemInput, 0, len(ids)), FakePayment: input.FakePayment}
	for _, id := range ids {
		normalized.Items = append(normalized.Items, ItemInput{id, quantities[id]})
	}
	body, err := json.Marshal(normalized)
	if err != nil {
		return OrderInput{}, [32]byte{}, err
	}
	return normalized, sha256.Sum256(body), nil
}

func NewID() (string, error) {
	var value [16]byte
	if _, err := rand.Read(value[:]); err != nil {
		return "", err
	}
	value[6] = value[6]&0x0f | 0x40
	value[8] = value[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", value[0:4], value[4:6], value[6:8], value[8:10], value[10:16]), nil
}
