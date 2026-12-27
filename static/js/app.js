// ==========================================
// STATIONERY SHOP BILLING & INVENTORY SYSTEM
// ==========================================


// ==========================================
// 1. DOM ELEMENTS
// ==========================================

// Inventory

const productList = document.getElementById("product-list");
const productCount = document.getElementById("product-count");

const addProductBtn = document.getElementById("add-product-btn");
const productFormSection = document.getElementById("product-form-section");
const productForm = document.getElementById("product-form");

const formTitle = document.getElementById("form-title");
const productIdInput = document.getElementById("product-id");
const productNameInput = document.getElementById("product-name");
const productPriceInput = document.getElementById("product-price");
const productQuantityInput = document.getElementById("product-quantity");

const cancelFormBtn = document.getElementById("cancel-form-btn");
const formMessage = document.getElementById("form-message");
const saveProductBtn = document.getElementById("save-product-btn");

// Billing

const inventoryTabBtn = document.getElementById("inventory-tab-btn");
const billingTabBtn = document.getElementById("billing-tab-btn");

const inventoryTabPanel = document.getElementById("inventory-tab-panel");
const billingTabPanel = document.getElementById("billing-tab-panel");

const billingSearchInput = document.getElementById("billing-search-input");
const billingProductList = document.getElementById("billing-product-list");
const billingCartItems = document.getElementById("billing-cart-items");

const billSubtotal = document.getElementById("bill-subtotal");
const discountTypeInput = document.getElementById("discount-type");
const discountValueInput = document.getElementById("discount-value");
const billDiscount = document.getElementById("bill-discount");
const billTotal = document.getElementById("bill-total");
const billingMessage = document.getElementById("billing-message");
const finalizeBillBtn = document.getElementById("finalize-bill-btn");


// ==========================================
// 2. APPLICATION STATE
// ==========================================

let editingProductId = null;
let cart = [];
let billingProducts = [];
let billingProductsLoaded = false;


// ==========================================
// 3. SHARED HELPERS
// ==========================================

function sortProducts(products) {
    return [...products].sort((a, b) =>
        String(a.id).localeCompare(String(b.id))
    );
}

function showFormMessage(message, type) {
    formMessage.textContent = message;
    formMessage.className = `form-message ${type}`;
}


// ==========================================
// 4. INVENTORY — LOAD PRODUCTS
// ==========================================

async function loadProducts() {
    try {
        const response = await fetch("/api/products");

        if (!response.ok) {
            throw new Error("Unable to fetch products.");
        }

        const products = await response.json();

        if (!Array.isArray(products)) {
            throw new Error("Invalid product data received.");
        }

        const sortedProducts = sortProducts(products);

        productList.innerHTML = "";
        productCount.textContent = `${sortedProducts.length} products`;

        sortedProducts.forEach(product => {
            const row = document.createElement("tr");

            const idCell = document.createElement("td");
            idCell.textContent = product.id;

            const nameCell = document.createElement("td");
            nameCell.textContent = product.name;

            const priceCell = document.createElement("td");
            priceCell.textContent = new Intl.NumberFormat("en-IN", {
                style: "currency",
                currency: "INR"
            }).format(product.price);

            const quantityCell = document.createElement("td");
            quantityCell.textContent = product.quantity;

            const statusCell = document.createElement("td");
            statusCell.textContent =
                product.quantity > 0 ? "In Stock" : "Out of Stock";

            const actionsCell = document.createElement("td");
            actionsCell.classList.add("actions-cell");

            const editBtn = document.createElement("button");
            editBtn.type = "button";
            editBtn.textContent = "Edit";
            editBtn.classList.add("edit-btn");

            editBtn.addEventListener("click", () => {
                openEditForm(product);
            });

            const deleteBtn = document.createElement("button");
            deleteBtn.type = "button";
            deleteBtn.textContent = "Delete";
            deleteBtn.classList.add("delete-btn");

            deleteBtn.addEventListener("click", () => {
                deleteProduct(product);
            });

            actionsCell.append(editBtn, deleteBtn);

            row.append(
                idCell,
                nameCell,
                priceCell,
                quantityCell,
                statusCell,
                actionsCell
            );

            productList.appendChild(row);
        });

        return true;

    } catch (error) {
        productCount.textContent = "Unable to load products";
        productList.innerHTML = "";

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 6;
        cell.textContent = "Could not load inventory. Please try again.";

        row.appendChild(cell);
        productList.appendChild(row);

        console.error("Product loading error:", error);

        return false;
    }
}


// ==========================================
// 5. INVENTORY — PRODUCT FORM
// ==========================================

function openAddForm() {
    editingProductId = null;

    productForm.reset();
    productIdInput.readOnly = false;

    formTitle.textContent = "Add New Product";

    formMessage.textContent = "";
    formMessage.className = "form-message";

    productFormSection.hidden = false;

    productFormSection.scrollIntoView({
        behavior: "smooth",
        block: "start"
    });
}

function openEditForm(product) {
    editingProductId = product.id;

    productIdInput.value = product.id;
    productNameInput.value = product.name;
    productPriceInput.value = product.price;
    productQuantityInput.value = product.quantity;

    productIdInput.readOnly = true;

    formTitle.textContent = "Edit Product";

    formMessage.textContent = "";
    formMessage.className = "form-message";

    productFormSection.hidden = false;

    productFormSection.scrollIntoView({
        behavior: "smooth",
        block: "start"
    });
}

function closeProductForm() {
    productForm.reset();

    editingProductId = null;
    productIdInput.readOnly = false;

    formMessage.textContent = "";
    formMessage.className = "form-message";

    productFormSection.hidden = true;
}


// ==========================================
// 6. INVENTORY — SAVE PRODUCT
// ==========================================

productForm.addEventListener("submit", async event => {
    event.preventDefault();

    if (!productForm.reportValidity()) {
        return;
    }

    const product = {
        id: productIdInput.value.trim(),
        name: productNameInput.value.trim(),
        price: Number(productPriceInput.value),
        quantity: Number(productQuantityInput.value)
    };

    const isEditing = editingProductId !== null;

    const url = isEditing
        ? `/api/products/${encodeURIComponent(editingProductId)}`
        : "/api/products";

    const method = isEditing ? "PUT" : "POST";

    saveProductBtn.disabled = true;
    saveProductBtn.textContent = "Saving...";

    try {
        const response = await fetch(url, {
            method,
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(product)
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Unable to save product.");
        }

        const refreshed = await loadProducts();

        if (!refreshed) {
            showFormMessage(
                "Product saved, but inventory could not refresh. Please reload.",
                "error"
            );
            return;
        }

        closeProductForm();

        billingProductsLoaded = false;

        if (!billingTabPanel.hidden) {
            await loadBillingProducts(true);
        }

    } catch (error) {
        showFormMessage(error.message, "error");
        console.error("Product save error:", error);

    } finally {
        saveProductBtn.disabled = false;
        saveProductBtn.textContent = "Save Product";
    }
});

// ==========================================
// 7. INVENTORY — DELETE PRODUCT
// ==========================================

async function deleteProduct(product) {
    const confirmed = confirm(
        `Are you sure you want to delete "${product.name}"?`
    );

    if (!confirmed) {
        return;
    }

    try {
        const response = await fetch(
            `/api/products/${encodeURIComponent(product.id)}`,
            {
                method: "DELETE"
            }
        );

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Unable to delete product.");
        }

        // Remove the deleted product from the cart.
        cart = cart.filter(item => item.id !== product.id);

        renderCart();

        const refreshed = await loadProducts();

        if (!refreshed) {
            alert(
                "Product deleted, but inventory could not refresh. Please reload."
            );
        }

        // Refresh billing product data.
        billingProductsLoaded = false;

        if (!billingTabPanel.hidden) {
            await loadBillingProducts(true);
        }

    } catch (error) {
        alert(error.message);
        console.error("Product deletion error:", error);
    }
}


// ==========================================
// 8. INVENTORY — EVENT LISTENERS
// ==========================================

addProductBtn.addEventListener("click", openAddForm);
cancelFormBtn.addEventListener("click", closeProductForm);


// ==========================================
// 9. BILLING — TAB NAVIGATION
// ==========================================

function switchTab(activeTab) {
    const showInventory = activeTab === "inventory";

    inventoryTabPanel.hidden = !showInventory;
    billingTabPanel.hidden = showInventory;

    inventoryTabBtn.classList.toggle("active", showInventory);
    billingTabBtn.classList.toggle("active", !showInventory);

    inventoryTabBtn.setAttribute("aria-selected", showInventory);
    billingTabBtn.setAttribute("aria-selected", !showInventory);

    if (!showInventory) {
        loadBillingProducts();
    }
}

inventoryTabBtn.addEventListener("click", () => {
    switchTab("inventory");
});

billingTabBtn.addEventListener("click", () => {
    switchTab("billing");
});


// ==========================================
// 10. BILLING — LOAD PRODUCTS
// ==========================================

async function loadBillingProducts(forceRefresh = false) {
    if (billingProductsLoaded && !forceRefresh) {
        return;
    }

    try {
        const response = await fetch("/api/products");

        if (!response.ok) {
            throw new Error("Could not load products.");
        }

        const products = await response.json();

        if (!Array.isArray(products)) {
            throw new Error("Invalid product data received.");
        }

        billingProducts = sortProducts(products);

        // Synchronise existing cart entries with current inventory.
        const latestProducts = new Map(
            billingProducts.map(product => [product.id, product])
        );

        cart = cart
            .filter(item => latestProducts.has(item.id))
            .map(item => {
                const latestProduct = latestProducts.get(item.id);

                return {
                    ...item,
                    name: latestProduct.name,
                    price: Number(latestProduct.price)
                };
            });

        billingProductsLoaded = true;

        renderBillingProducts();
        renderCart();

    } catch (error) {
        billingProductsLoaded = false;

        billingProductList.textContent = "Unable to load products.";

        console.error("Billing product loading error:", error);
    }
}


// ==========================================
// 11. BILLING — SEARCH AND DISPLAY PRODUCTS
// ==========================================

function renderBillingProducts() {
    const searchTerm = billingSearchInput.value.trim().toLowerCase();

    billingProductList.innerHTML = "";

    const filteredProducts = billingProducts.filter(product => {
        const name = String(product.name).toLowerCase();
        const id = String(product.id).toLowerCase();

        return (
            name.includes(searchTerm) ||
            id.includes(searchTerm)
        );
    });

    if (filteredProducts.length === 0) {
        billingProductList.textContent = "No matching products found.";
        return;
    }

    filteredProducts.forEach(product => {
        const productCard = document.createElement("div");
        productCard.className = "billing-product-card";

        const details = document.createElement("div");

        const name = document.createElement("h3");
        name.textContent = product.name;

        const id = document.createElement("p");
        id.className = "product-id";
        id.textContent = `Product ID: ${product.id}`;

        const price = document.createElement("p");
        price.textContent =
            `₹${Number(product.price).toFixed(2)}`;

        const stock = document.createElement("small");
        stock.textContent = `Available: ${product.quantity}`;

        details.append(name, id, price, stock);

        const addButton = document.createElement("button");
        addButton.type = "button";
        addButton.className = "add-to-cart-btn";
        addButton.textContent = "Add";

        // Disable Add when product is out of stock.
        addButton.disabled = product.quantity <= 0;

        addButton.addEventListener("click", () => {
            addToCart(product);
        });

        productCard.append(details, addButton);

        billingProductList.appendChild(productCard);
    });
}


// ==========================================
// 12. BILLING — SEARCH EVENT
// ==========================================

billingSearchInput.addEventListener("input", renderBillingProducts);


// ==========================================
// 13. BILLING — ADD PRODUCT TO CART
// ==========================================

function addToCart(product) {
    const existingItem = cart.find(
        item => item.id === product.id
    );

    const currentQuantity = existingItem
        ? existingItem.quantity
        : 0;

    if (currentQuantity >= product.quantity) {
        billingMessage.textContent =
            `Only ${product.quantity} units of ${product.name} are available.`;

        return;
    }

    if (existingItem) {
        existingItem.quantity += 1;

    } else {
        cart.push({
            id: product.id,
            name: product.name,
            price: Number(product.price),
            quantity: 1
        });
    }

    billingMessage.textContent = "";
    renderCart();
}


// ==========================================
// 14. BILLING — CALCULATE AND DISPLAY SUMMARY
// ==========================================

let billingCalculationRequest = 0;

function formatCurrency(amount) {
    return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR"
    }).format(amount);
}

async function renderBillSummary() {
    const requestId = ++billingCalculationRequest;

    const cartSubtotal = cart.reduce(
        (total, item) => total + item.price * item.quantity,
        0
    );

    billSubtotal.textContent = formatCurrency(cartSubtotal);
    billDiscount.textContent = formatCurrency(0);
    billTotal.textContent = formatCurrency(cartSubtotal);
    billingMessage.textContent = "";

    // Reset discount when the cart becomes empty.
    if (cart.length === 0) {
        discountValueInput.value = "0";
        return;
    }

    const rawDiscountValue = discountValueInput.value.trim();

    if (rawDiscountValue === "") {
        billingMessage.textContent = "Please enter a discount value.";
        return;
    }

    const discountValue = Number(rawDiscountValue);

    if (!Number.isFinite(discountValue) || discountValue < 0) {
        billingMessage.textContent =
            "Enter a valid non-negative discount.";
        return;
    }

    if (
        discountTypeInput.value === "percentage" &&
        discountValue > 100
    ) {
        billingMessage.textContent =
            "Percentage discount cannot exceed 100%.";
        return;
    }

    try {
        const response = await fetch("/api/billing/calculate", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                items: cart.map(item => ({
                    id: item.id,
                    quantity: item.quantity
                })),
                discount: {
                    type: discountTypeInput.value,
                    value: discountValue
                }
            })
        });

        const result = await response.json();

        // Ignore an older response if a newer calculation was requested.
        if (requestId !== billingCalculationRequest) {
            return;
        }

        if (!response.ok) {
            throw new Error(result.error || "Unable to calculate bill.");
        }

        billSubtotal.textContent = formatCurrency(result.subtotal);
        billDiscount.textContent = formatCurrency(result.discount_amount);
        billTotal.textContent = formatCurrency(result.total);

    } catch (error) {
        if (requestId === billingCalculationRequest) {
            billingMessage.textContent = error.message;
        }

        console.error("Billing calculation error:", error);
    }
}


// ==========================================
// 15. BILLING — DISPLAY CART
// ==========================================

function renderCart() {
    renderBillSummary();

    billingCartItems.innerHTML = "";
    finalizeBillBtn.disabled = cart.length === 0;

    if (cart.length === 0) {
        billingCartItems.textContent = "No products added yet.";
        return;
    }

    cart.forEach(item => {
        const cartItem = document.createElement("div");
        cartItem.className = "cart-item";

        const details = document.createElement("div");

        const name = document.createElement("h4");
        name.textContent = item.name;

        const price = document.createElement("p");
        price.textContent =
            `₹${item.price.toFixed(2)} × ${item.quantity}`;

        details.append(name, price);

        const controls = document.createElement("div");
        controls.className = "cart-controls";

        const decreaseBtn = document.createElement("button");
        decreaseBtn.type = "button";
        decreaseBtn.textContent = "−";

        decreaseBtn.setAttribute(
            "aria-label",
            `Decrease ${item.name} quantity`
        );

        decreaseBtn.addEventListener("click", () => {
            updateCartQuantity(item.id, -1);
        });

        const quantity = document.createElement("span");
        quantity.textContent = item.quantity;

        const increaseBtn = document.createElement("button");
        increaseBtn.type = "button";
        increaseBtn.textContent = "+";

        increaseBtn.setAttribute(
            "aria-label",
            `Increase ${item.name} quantity`
        );

        increaseBtn.addEventListener("click", () => {
            updateCartQuantity(item.id, 1);
        });

        controls.append(
            decreaseBtn,
            quantity,
            increaseBtn
        );

        cartItem.append(details, controls);

        billingCartItems.appendChild(cartItem);
    });
}


// ==========================================
// 16. BILLING — UPDATE CART QUANTITY
// ==========================================

function updateCartQuantity(productId, change) {
    const item = cart.find(
        product => product.id === productId
    );

    if (!item) {
        return;
    }

    const inventoryProduct = billingProducts.find(
        product => product.id === productId
    );

    if (!inventoryProduct) {
        return;
    }

    const newQuantity = item.quantity + change;

    if (newQuantity > inventoryProduct.quantity) {
        billingMessage.textContent =
            `Only ${inventoryProduct.quantity} units of ${item.name} are available.`;

        return;
    }

    if (newQuantity <= 0) {
        cart = cart.filter(
            product => product.id !== productId
        );
    } else {
        item.quantity = newQuantity;
    }

    billingMessage.textContent = "";
    renderCart();
}


// ==========================================
// 17. BILLING — FINALIZE BILL / CHECKOUT
// ==========================================

async function finalizeBill() {
    if (cart.length === 0) {
        return;
    }

    finalizeBillBtn.disabled = true;
    finalizeBillBtn.textContent = "Processing...";

    const payload = {
        items: cart.map(item => ({
            id: item.id,
            quantity: item.quantity
        })),
        discount: {
            type: discountTypeInput.value,
            value: Number(discountValueInput.value)
        }
    };

    try {
        const response = await fetch("/api/billing/checkout", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(payload)
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(
                result.error || "Unable to finalize bill."
            );
        }

        // Checkout succeeded. Clear the cart.
        cart = [];
        discountValueInput.value = "0";

       // Refresh both Inventory and Billing after successful checkout.
        const inventoryRefreshed = await loadProducts();

        await loadBillingProducts(true);

        renderCart();

        billingMessage.textContent = inventoryRefreshed
            ? `Bill finalized successfully! Total: ${formatCurrency(result.total)}`
            : `Bill finalized successfully! Total: ${formatCurrency(result.total)}. Please reload Inventory to see updated stock.`;
        // Display success message after refresh.
        billingMessage.textContent =
            `Bill finalized successfully! Total: ${formatCurrency(result.total)}`;

    } catch (error) {
        billingMessage.textContent = error.message;

        console.error("Checkout error:", error);

    } finally {
        finalizeBillBtn.textContent = "Finalize Bill";
        finalizeBillBtn.disabled = cart.length === 0;
    }
}

finalizeBillBtn.addEventListener("click", finalizeBill);


// ==========================================
// 18. INITIAL APPLICATION LOAD
// ==========================================

discountTypeInput.addEventListener("change", renderBillSummary);
discountValueInput.addEventListener("input", renderBillSummary);

loadProducts();