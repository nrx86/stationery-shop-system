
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

// Navigation
const inventoryTabBtn = document.getElementById("inventory-tab-btn");
const billingTabBtn = document.getElementById("billing-tab-btn");
const dashboardTabBtn = document.getElementById("dashboard-tab-btn");
const salesTabBtn = document.getElementById("sales-tab-btn");

const inventoryTabPanel = document.getElementById("inventory-tab-panel");
const billingTabPanel = document.getElementById("billing-tab-panel");
const dashboardTabPanel = document.getElementById("dashboard-tab-panel");
const salesTabPanel = document.getElementById("sales-tab-panel");
const logoutBtn = document.getElementById("logout-btn");

// Dashboard and sales history
const dashboardTotalSales = document.getElementById("dashboard-total-sales");
const dashboardSaleCount = document.getElementById("dashboard-sale-count");
const dashboardProductCount = document.getElementById("dashboard-product-count");
const dashboardLowStockCount = document.getElementById("dashboard-low-stock-count");
const dashboardMessage = document.getElementById("dashboard-message");
const salesHistoryList = document.getElementById("sales-history-list");
const salesMessage = document.getElementById("sales-message");
const salesPreviousButton = document.getElementById("sales-previous-page");
const salesNextButton = document.getElementById("sales-next-page");
const salesPageLabel = document.getElementById("sales-page-label");
let salesHistoryPage = 1;
let salesHistoryTotalPages = 1;

salesPreviousButton?.addEventListener("click", () => {
    if (salesHistoryPage > 1) {
        loadSalesHistory(salesHistoryPage - 1);
    }
});

salesNextButton?.addEventListener("click", () => {
    if (salesHistoryPage < salesHistoryTotalPages) {
        loadSalesHistory(salesHistoryPage + 1);
    }
});

// Billing
const billingSearchInput = document.getElementById("billing-search-input");
const billingProductList = document.getElementById("billing-product-list");
const billingResultsCount = document.getElementById("billing-results-count");
const billingCartItems = document.getElementById("billing-cart-items");

const billSubtotal = document.getElementById("bill-subtotal");
const discountTypeInput = document.getElementById("discount-type");
const discountValueInput = document.getElementById("discount-value");
const billDiscount = document.getElementById("bill-discount");
const billTotal = document.getElementById("bill-total");

const billingMessage = document.getElementById("billing-message");
const finalizeBillBtn = document.getElementById("finalize-bill-btn");

// Payment and receipt
const paymentMethodInput = document.getElementById("payment-method");
const receiptSection = document.getElementById("receipt-section");
const receiptContent = document.getElementById("receipt-content");
const printReceiptBtn = document.getElementById("print-receipt-btn");


// ==========================================
// 2. APPLICATION STATE
// ==========================================

let editingProductId = null;

let cart = [];

let billingProducts = [];

let billingProductsLoaded = false;

let billingCalculationRequest = 0;

let checkoutInProgress = false;

let checkoutId = null;


// ==========================================
// 3. SHARED HELPERS
// ==========================================

function sortProducts(products) {
    return [...products].sort((a, b) =>
        String(a.id).localeCompare(String(b.id))
    );
}


function formatCurrency(amount) {
    return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR"
    }).format(Number(amount) || 0);
}


function showFormMessage(message, type) {
    formMessage.textContent = message;
    formMessage.className = `form-message ${type}`;
}


function hideReceipt() {
    receiptSection.hidden = true;
    receiptContent.replaceChildren();
}


function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[character]);
}


function csrfHeaders(extraHeaders = {}) {
    const token = document.querySelector("meta[name='csrf-token']")?.content;

    return {
        ...extraHeaders,
        "X-CSRF-Token": token || ""
    };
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

        productList.replaceChildren();

        productCount.textContent = `${sortedProducts.length} products`;

        if (sortedProducts.length === 0) {

            const row = document.createElement("tr");
            row.classList.add("inventory-empty-row");
            const cell = document.createElement("td");

            cell.colSpan = 6;
            cell.textContent = "No products available.";

            row.appendChild(cell);
            productList.appendChild(row);

            return true;
        }

        sortedProducts.forEach(product => {

            const row = document.createElement("tr");
            row.classList.add("inventory-row");

            const idCell = document.createElement("td");
            idCell.dataset.label = "Product ID";
            idCell.textContent = product.id;

            const nameCell = document.createElement("td");
            nameCell.dataset.label = "Product name";
            nameCell.textContent = product.name;

            const priceCell = document.createElement("td");
            priceCell.dataset.label = "Unit price";
            priceCell.textContent = formatCurrency(product.price);

            const quantityCell = document.createElement("td");
            quantityCell.dataset.label = "Available stock";
            quantityCell.classList.add("stock-quantity");
            quantityCell.textContent = product.quantity;

            const statusCell = document.createElement("td");
            statusCell.dataset.label = "Stock status";
            const stockBadge = document.createElement("span");
            const stockQuantity = Number(product.quantity);
            stockBadge.classList.add("stock-badge");

            if (stockQuantity <= 0) {
                stockBadge.classList.add("stock-badge--out");
                stockBadge.textContent = "Out of stock";
            } else if (stockQuantity <= 10) {
                stockBadge.classList.add("stock-badge--low");
                stockBadge.textContent = "Low stock";
            } else {
                stockBadge.classList.add("stock-badge--in");
                stockBadge.textContent = "In stock";
            }
            statusCell.appendChild(stockBadge);

            const actionsCell = document.createElement("td");
            actionsCell.dataset.label = "Actions";
            actionsCell.classList.add("actions-cell");

            // Edit button
            const editBtn = document.createElement("button");

            editBtn.type = "button";
            editBtn.textContent = "Edit";
            editBtn.classList.add("edit-btn");

            editBtn.addEventListener("click", () => {
                openEditForm(product);
            });

            // Delete button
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

        productList.replaceChildren();

        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 6;

        cell.textContent =
            "Could not load inventory. Please try again.";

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

            headers: csrfHeaders({
                "Content-Type": "application/json"
            }),

            body: JSON.stringify(product)

        });

        const result = await response.json();

        if (!response.ok) {

            throw new Error(
                result.error || "Unable to save product."
            );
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
                method: "DELETE",
                headers: csrfHeaders()
            }
        );

        const result = await response.json();

        if (!response.ok) {

            throw new Error(
                result.error || "Unable to delete product."
            );
        }

        // Remove deleted product from cart.
        cart = cart.filter(item => item.id !== product.id);

        hideReceipt();

        renderCart();

        const refreshed = await loadProducts();

        if (!refreshed) {

            alert(
                "Product deleted, but inventory could not refresh. Please reload."
            );
        }

        // Refresh billing inventory.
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

    const tabs = {
        inventory: [inventoryTabBtn, inventoryTabPanel],
        billing: [billingTabBtn, billingTabPanel],
        dashboard: [dashboardTabBtn, dashboardTabPanel],
        sales: [salesTabBtn, salesTabPanel]
    };

    Object.entries(tabs).forEach(([tabName, [button, panel]]) => {
        const isActive = tabName === activeTab;
        panel.hidden = !isActive;
        button.classList.toggle("active", isActive);
        button.setAttribute("aria-selected", String(isActive));
    });

    if (activeTab === "billing") {
        loadBillingProducts();
    }

    if (activeTab === "dashboard") {
        loadDashboard();
    }

    if (activeTab === "sales") {
        loadSalesHistory();
    }
}


inventoryTabBtn.addEventListener("click", () => {
    switchTab("inventory");
});


billingTabBtn.addEventListener("click", () => {
    switchTab("billing");
});


dashboardTabBtn.addEventListener("click", () => {
    switchTab("dashboard");
});


salesTabBtn.addEventListener("click", () => {
    switchTab("sales");
});


// ==========================================
// 10. DASHBOARD AND SALES HISTORY
// ==========================================

async function loadDashboard() {
    try {
        const response = await fetch("/api/dashboard");
        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Unable to load dashboard.");
        }

        dashboardTotalSales.textContent = formatCurrency(result.total_sales);
        dashboardSaleCount.textContent = result.sale_count;
        dashboardProductCount.textContent = result.product_count;
        dashboardLowStockCount.textContent = result.low_stock_count;
        dashboardMessage.textContent = "";
    } catch (error) {
        dashboardMessage.textContent = error.message;
        console.error("Dashboard loading error:", error);
    }
}


function historicalSaleItemCount(sale) {
    return sale.items.reduce(
        (total, item) => total + Number(item.quantity || 0),
        0
    );
}


async function loadSalesHistory(page = salesHistoryPage) {
    try {
        const response = await fetch(`/api/sales?page=${page}&page_size=50`);
        const sales = await response.json();

        if (!response.ok || !Array.isArray(sales)) {
            throw new Error(sales.error || "Unable to load sales history.");
        }

        salesHistoryPage = Number(response.headers.get("X-Page")) || page;
        salesHistoryTotalPages = Number(response.headers.get("X-Total-Pages")) || 1;

        if (salesPreviousButton) {
            salesPreviousButton.disabled = salesHistoryPage <= 1;
        }
        if (salesNextButton) {
            salesNextButton.disabled = salesHistoryPage >= salesHistoryTotalPages;
        }
        if (salesPageLabel) {
            const total = Number(response.headers.get("X-Total-Count")) || 0;
            salesPageLabel.textContent = total === 0
                ? "No transactions"
                : `Page ${salesHistoryPage} of ${salesHistoryTotalPages} · ${total} transactions`;
        }

        salesHistoryList.replaceChildren();

        if (sales.length === 0) {
            const row = document.createElement("tr");
            const cell = document.createElement("td");
            cell.colSpan = 6;
            cell.textContent = "No completed sales on this page.";
            row.appendChild(cell);
            salesHistoryList.appendChild(row);
            return;
        }

        sales.forEach(sale => {
            const row = document.createElement("tr");
            const date = new Date(sale.timestamp);
            const formattedDate = Number.isNaN(date.getTime())
                ? sale.timestamp
                : date.toLocaleString();

            [
                sale.bill_id,
                formattedDate,
                sale.payment_method,
                `${historicalSaleItemCount(sale)} units`,
                formatCurrency(sale.total)
            ].forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.appendChild(cell);
            });

            const actionsCell = document.createElement("td");
            const viewButton = document.createElement("button");
            viewButton.type = "button";
            viewButton.className = "secondary-btn";
            viewButton.textContent = "View / Print";
            viewButton.addEventListener("click", () => {
                switchTab("billing");
                generateReceipt(sale);
            });
            actionsCell.appendChild(viewButton);
            row.appendChild(actionsCell);
            salesHistoryList.appendChild(row);
        });

        salesMessage.textContent = "";
    } catch (error) {
        salesMessage.textContent = error.message;
        console.error("Sales history loading error:", error);
    }
}


// ==========================================
// 11. BILLING — LOAD PRODUCTS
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

        // Synchronise cart with latest inventory.
        const latestProducts = new Map(
            billingProducts.map(product => [
                product.id,
                product
            ])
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

        billingProductList.textContent =
            "Unable to load products.";

        console.error(
            "Billing product loading error:",
            error
        );

    }
}


// ==========================================
// 11. BILLING — SEARCH AND DISPLAY PRODUCTS
// ==========================================

function renderBillingProducts() {

    const searchTerm = billingSearchInput.value
        .trim()
        .toLowerCase();

    billingProductList.replaceChildren();

    const filteredProducts = billingProducts.filter(product => {
        const name = String(product.name).toLowerCase();
        const id = String(product.id).toLowerCase();

        return name.includes(searchTerm) || id.includes(searchTerm);
    });

    billingResultsCount.textContent =
        `${filteredProducts.length} matching product${filteredProducts.length === 1 ? "" : "s"}`;

    if (filteredProducts.length === 0) {
        billingProductList.textContent = "No matching products found.";
        return;
    }

    filteredProducts.forEach(product => {
        const productCard = document.createElement("div");
        productCard.className = "billing-product-card";
        productCard.setAttribute("role", "listitem");

        const details = document.createElement("div");
        const name = document.createElement("h3");
        name.textContent = product.name;

        const id = document.createElement("p");
        id.className = "product-id";
        id.textContent = `Product ID: ${product.id}`;

        const price = document.createElement("p");
        price.className = "product-price";
        price.textContent = formatCurrency(product.price);

        const available = Number(product.quantity);
        const stock = document.createElement("small");
        stock.className = "product-stock";

        if (available <= 0) {
            stock.classList.add("product-stock--out");
            stock.textContent = "Out of stock";
        } else if (available <= 10) {
            stock.classList.add("product-stock--low");
            stock.textContent = `Low stock · ${available} available`;
        } else {
            stock.textContent = `${available} available`;
        }

        details.append(name, id, price, stock);

        const addButton = document.createElement("button");
        addButton.type = "button";
        addButton.className = "add-to-cart-btn";
        addButton.textContent = available <= 0 ? "Unavailable" : "Add";
        addButton.disabled = available <= 0;
        addButton.setAttribute(
            "aria-label",
            available <= 0
                ? `${product.name} is out of stock`
                : `Add ${product.name} to current order`
        );
        addButton.addEventListener("click", () => addToCart(product));

        productCard.append(details, addButton);
        billingProductList.appendChild(productCard);
    });
}


// ==========================================
// 12. BILLING — SEARCH EVENT
// ==========================================

billingSearchInput.addEventListener(
    "input",
    renderBillingProducts
);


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

    // Check available stock.
    if (currentQuantity >= Number(product.quantity)) {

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

    hideReceipt();

    checkoutId = null;

    billingMessage.textContent = "";

    renderCart();

}


// ==========================================
// 14. BILLING — CALCULATE BILL SUMMARY
// ==========================================

async function renderBillSummary() {

    const requestId = ++billingCalculationRequest;

    // Calculate local subtotal first.
    const cartSubtotal = cart.reduce(

        (total, item) =>
            total + item.price * item.quantity,

        0

    );

    billSubtotal.textContent =
        formatCurrency(cartSubtotal);

    billDiscount.textContent =
        formatCurrency(0);

    billTotal.textContent =
        formatCurrency(cartSubtotal);


    // Reset discount when cart is empty.
    if (cart.length === 0) {

        discountValueInput.value = "0";

        return;
    }

    const rawDiscountValue =
        discountValueInput.value.trim();

    if (rawDiscountValue === "") {

        billingMessage.textContent =
            "Please enter a discount value.";

        return;
    }

    const discountValue = Number(rawDiscountValue);

    if (
        !Number.isFinite(discountValue) ||
        discountValue < 0
    ) {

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

        const response = await fetch(
            "/api/billing/calculate",
            {

                method: "POST",

                headers: csrfHeaders({
                    "Content-Type": "application/json"
                }),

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

            }
        );

        const result = await response.json();

        // Ignore older calculation responses.
        if (requestId !== billingCalculationRequest) {
            return;
        }

        if (!response.ok) {

            throw new Error(
                result.error || "Unable to calculate bill."
            );

        }

        billSubtotal.textContent =
            formatCurrency(result.subtotal);

        billDiscount.textContent =
            formatCurrency(result.discount_amount);

        billTotal.textContent =
            formatCurrency(result.total);

    } catch (error) {

        if (requestId === billingCalculationRequest) {

            billingMessage.textContent = error.message;

        }

        console.error(
            "Billing calculation error:",
            error
        );

    }

}


// ==========================================
// 15. BILLING — DISPLAY CART
// ==========================================

function renderCart() {

    renderBillSummary();

    billingCartItems.replaceChildren();

    finalizeBillBtn.disabled =
        cart.length === 0 || checkoutInProgress;

    if (cart.length === 0) {

        billingCartItems.textContent =
            "No products added yet.";

        return;
    }

    cart.forEach(item => {

        const cartItem = document.createElement("div");

        cartItem.className = "cart-item";
        cartItem.setAttribute("role", "listitem");

        const details = document.createElement("div");

        const name = document.createElement("h4");

        name.textContent = item.name;

        const price = document.createElement("p");

        price.textContent =
            `${formatCurrency(item.price)} × ${item.quantity}`;

        details.append(
            name,
            price
        );

        const controls = document.createElement("div");

        controls.className = "cart-controls";

        // Decrease quantity.
        const decreaseBtn = document.createElement("button");

        decreaseBtn.type = "button";

        decreaseBtn.textContent = "−";

        decreaseBtn.setAttribute(
            "aria-label",
            `Decrease ${item.name} quantity`
        );

        decreaseBtn.disabled = checkoutInProgress;

        decreaseBtn.addEventListener("click", () => {

            updateCartQuantity(item.id, -1);

        });

        // Current quantity.
        const quantity = document.createElement("span");

        quantity.className = "cart-quantity";
        quantity.textContent = item.quantity;
        quantity.setAttribute("aria-label", "Quantity for " + item.name);

        // Increase quantity.
        const increaseBtn = document.createElement("button");

        increaseBtn.type = "button";

        increaseBtn.textContent = "+";

        increaseBtn.setAttribute(
            "aria-label",
            `Increase ${item.name} quantity`
        );

        increaseBtn.disabled = checkoutInProgress;

        increaseBtn.addEventListener("click", () => {

            updateCartQuantity(item.id, 1);

        });

        controls.append(
            decreaseBtn,
            quantity,
            increaseBtn
        );

        cartItem.append(
            details,
            controls
        );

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

    // Prevent quantity exceeding stock.
    if (newQuantity > Number(inventoryProduct.quantity)) {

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

    hideReceipt();

    checkoutId = null;

    billingMessage.textContent = "";

    renderCart();

}


// ==========================================
// 17. BILLING — GENERATE RECEIPT
// ==========================================

function generateReceipt(bill) {

    receiptContent.replaceChildren();

    const paper = document.createElement("article");
    paper.className = "receipt-paper";

    const header = document.createElement("header");
    header.className = "receipt-header";

    const mark = document.createElement("span");
    mark.className = "receipt-brand-mark";
    mark.textContent = "S.";

    const heading = document.createElement("h2");
    heading.textContent = "STATIONERY SHOP";

    const subtitle = document.createElement("p");
    subtitle.className = "receipt-kicker";
    subtitle.textContent = "SALES RECEIPT";

    header.append(mark, heading, subtitle);

    const metadata = document.createElement("dl");
    metadata.className = "receipt-meta";

    const addMeta = (label, value) => {
        const item = document.createElement("div");
        item.className = "receipt-meta-item";

        const term = document.createElement("dt");
        term.textContent = label;

        const detail = document.createElement("dd");
        detail.textContent = String(value ?? "—");

        item.append(term, detail);
        metadata.appendChild(item);
    };

    const billDate = new Date(bill.timestamp);
    const formattedDate = Number.isNaN(billDate.getTime())
        ? bill.timestamp
        : billDate.toLocaleString();

    addMeta("Bill ID", bill.bill_id);
    addMeta("Date", formattedDate);
    addMeta("Payment", bill.payment_method);

    const itemsSection = document.createElement("section");
    itemsSection.className = "receipt-items";

    const itemsHeading = document.createElement("h3");
    itemsHeading.textContent = "Purchased items";

    const table = document.createElement("table");
    table.className = "receipt-items-table";
    table.setAttribute("aria-label", "Purchased items");

    const tableHead = document.createElement("thead");
    const headerRow = document.createElement("tr");

    ["Item", "Qty", "Unit price", "Amount"].forEach(label => {
        const cell = document.createElement("th");
        cell.scope = "col";
        cell.textContent = label;
        headerRow.appendChild(cell);
    });

    tableHead.appendChild(headerRow);

    const tableBody = document.createElement("tbody");

    bill.items.forEach(item => {
        const row = document.createElement("tr");

        const itemName = document.createElement("td");
        itemName.className = "receipt-item-name";
        itemName.textContent = item.product_name;

        const quantity = document.createElement("td");
        quantity.className = "receipt-number";
        quantity.textContent = String(item.quantity);

        const unitPrice = document.createElement("td");
        unitPrice.className = "receipt-number";
        unitPrice.textContent = formatCurrency(item.unit_price);

        const lineTotal = document.createElement("td");
        lineTotal.className = "receipt-number";
        lineTotal.textContent = formatCurrency(item.line_total);

        row.append(itemName, quantity, unitPrice, lineTotal);
        tableBody.appendChild(row);
    });

    table.append(tableHead, tableBody);
    itemsSection.append(itemsHeading, table);

    const totals = document.createElement("section");
    totals.className = "receipt-totals";
    totals.setAttribute("aria-label", "Bill totals");

    const addTotal = (label, value, className = "") => {
        const row = document.createElement("div");
        row.className = "receipt-total-row";
        if (className) row.classList.add(className);

        const name = document.createElement("span");
        name.textContent = label;

        const amount = document.createElement("strong");
        amount.textContent = formatCurrency(value);

        row.append(name, amount);
        totals.appendChild(row);
    };

    addTotal("Subtotal", bill.subtotal);
    addTotal("Discount", bill.discount_amount);
    addTotal("Total paid", bill.total, "receipt-total-row--grand");

    const footer = document.createElement("footer");
    footer.className = "receipt-footer";

    const divider = document.createElement("hr");
    const thankYou = document.createElement("p");
    thankYou.textContent = "Thank you for shopping with us.";

    const note = document.createElement("small");
    note.textContent = "Please retain this receipt for your records.";

    footer.append(divider, thankYou, note);
    paper.append(header, metadata, itemsSection, totals, footer);
    receiptContent.appendChild(paper);

    receiptSection.hidden = false;

    const prefersReducedMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    ).matches;

    receiptSection.scrollIntoView({
        behavior: prefersReducedMotion ? "auto" : "smooth",
        block: "nearest"
    });
}


// ==========================================
// 18. BILLING — FINALIZE CHECKOUT
// ==========================================

async function finalizeBill() {

    if (checkoutInProgress || cart.length === 0) {
        return;
    }

    const paymentMethod = paymentMethodInput.value;

    if (!["Cash", "UPI"].includes(paymentMethod)) {

        billingMessage.textContent =
            "Please select a valid payment method.";

        return;
    }

const rawDiscountValue = discountValueInput.value.trim();

if (rawDiscountValue === "") {

    billingMessage.textContent =
        "Please enter a discount value before finalizing the bill.";

    discountValueInput.focus();

    return;
}

const discountValue = Number(rawDiscountValue);

if (
    !Number.isFinite(discountValue) ||
    discountValue < 0
) {

    billingMessage.textContent =
        "Please enter a valid discount value.";

    discountValueInput.focus();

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

    checkoutInProgress = true;

    if (!checkoutId) {
        checkoutId = window.crypto?.randomUUID?.() ||
            `checkout-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    }

    finalizeBillBtn.disabled = true;

    finalizeBillBtn.textContent = "Processing...";

    billingMessage.textContent = "";

    try {

        const response = await fetch(
            "/api/billing/checkout",
            {

                method: "POST",

                headers: csrfHeaders({
                    "Content-Type": "application/json",
                    "Idempotency-Key": checkoutId
                }),

                body: JSON.stringify({

                    items: cart.map(item => ({

                        id: item.id,

                        quantity: item.quantity

                    })),

                    discount: {

                        type: discountTypeInput.value,

                        value: discountValue

                    },

                    payment_method: paymentMethod

                })

            }
        );

        const result = await response.json();

        if (!response.ok) {

            throw new Error(
                result.error || "Checkout failed."
            );

        }

        if (!result.bill || !result.bill.bill_id) {

            throw new Error(
                "Checkout response did not contain a valid bill."
            );

        }

        // Checkout succeeded. Preserve the bill before refreshing.
        const completedBill = result.bill;

        cart = [];

        checkoutId = null;

        discountValueInput.value = "0";

        billingMessage.textContent =
            "Bill finalized successfully!";

        generateReceipt(completedBill);

        // Refresh inventory and billing data.
        billingProductsLoaded = false;

        try {

            await loadProducts();

            await loadBillingProducts(true);
            await loadDashboard();
            await loadSalesHistory();

        } catch (refreshError) {

            console.error(
                "Post-checkout refresh error:",
                refreshError
            );

            billingMessage.textContent =
                "Bill completed successfully, but inventory refresh failed. Please refresh the page.";

        }

    } catch (error) {

        billingMessage.textContent = error.message;

        console.error(
            "Checkout error:",
            error
        );

    } finally {

        checkoutInProgress = false;

        finalizeBillBtn.textContent = "Finalize Bill";

        renderCart();

    }

}


// ==========================================
// 19. BILLING — PRINT RECEIPT
// ==========================================

function printReceipt() {

    if (receiptSection.hidden) {
        return;
    }

    const printWindow = window.open(
        "",
        "_blank",
        "width=500,height=700"
    );

    if (!printWindow) {

        billingMessage.textContent =
            "Printing popup was blocked. Please allow popups for this site.";

        return;
    }

    const receiptHTML = receiptContent.innerHTML;

    printWindow.document.open();

    printWindow.document.write(`

        <!DOCTYPE html>

        <html lang="en">

        <head>

            <meta charset="UTF-8">

            <meta name="viewport"
                  content="width=device-width, initial-scale=1.0">

            <title>Sales Receipt</title>

            <style>

                * {
                    box-sizing: border-box;
                }

                body {
                    font-family: Arial, sans-serif;
                    color: #222;
                    background: #fff;
                    max-width: 640px;
                    margin: 30px auto;
                    padding: 20px;
                }

                h2, h3, p {
                    margin: 10px 0;
                }

                h2, h3 {
                    text-align: center;
                    overflow-wrap: anywhere;
                }

                h2 {
                    font-size: 22px;
                    letter-spacing: 1px;
                }

                p {
                    font-size: 13px;
                    line-height: 1.5;
                    overflow-wrap: anywhere;
                    word-break: normal;
                }

                hr {
                    border: none;
                    border-top: 1px dashed #777;
                    margin: 15px 0;
                }


                .receipt-paper {
                    max-width: 640px;
                    margin: 0 auto;
                    padding: 28px;
                    border: 1px solid #ddd2c1;
                    background: #fffdf8;
                    color: #252a31;
                }
                .receipt-header { text-align: center; }
                .receipt-brand-mark {
                    display: inline-grid;
                    place-items: center;
                    width: 34px;
                    height: 34px;
                    border: 1px solid #b58b5a;
                    color: #8d6b42;
                    font: 22px Georgia, serif;
                }
                .receipt-kicker {
                    color: #8d6b42;
                    font-size: 10px;
                    font-weight: 700;
                    letter-spacing: 1.6px;
                }
                .receipt-meta {
                    display: grid;
                    grid-template-columns: repeat(3, minmax(0, 1fr));
                    gap: 12px;
                    margin: 22px 0;
                    padding: 14px;
                    background: #f3eee3;
                }
                .receipt-meta-item dt {
                    color: #77766f;
                    font-size: 9px;
                    font-weight: 700;
                    text-transform: uppercase;
                }
                .receipt-meta-item dd {
                    margin: 4px 0 0;
                    font-size: 11px;
                    overflow-wrap: anywhere;
                }
                .receipt-items-table {
                    width: 100%;
                    border-collapse: collapse;
                    table-layout: fixed;
                }
                .receipt-items-table th,
                .receipt-items-table td {
                    padding: 9px 5px;
                    border-bottom: 1px solid #e2daca;
                    font-size: 11px;
                    text-align: left;
                    overflow-wrap: anywhere;
                }
                .receipt-items-table th {
                    color: #77766f;
                    font-size: 9px;
                    text-transform: uppercase;
                }
                .receipt-items-table th:first-child,
                .receipt-items-table td:first-child { width: 42%; }
                .receipt-number { text-align: right !important; }
                .receipt-totals {
                    width: min(100%, 280px);
                    margin: 20px 0 0 auto;
                }
                .receipt-total-row {
                    display: flex;
                    justify-content: space-between;
                    gap: 16px;
                    padding: 6px 0;
                    font-size: 12px;
                }
                .receipt-total-row--grand {
                    margin-top: 7px;
                    padding-top: 12px;
                    border-top: 1px solid #b58b5a;
                    font-size: 16px;
                    font-weight: 700;
                }
                .receipt-footer {
                    margin-top: 24px;
                    text-align: center;
                }
                .receipt-footer small { color: #77766f; }
                @media (max-width: 520px) {
                    .receipt-paper { padding: 18px 12px; }
                    .receipt-meta { grid-template-columns: 1fr; gap: 8px; }
                    .receipt-items-table th,
                    .receipt-items-table td { padding: 8px 3px; font-size: 10px; }
                }

                @media print {

                    body {
                        margin: 0;
                        padding: 10px;
                    }

                }

            </style>

        </head>

        <body>

            ${receiptHTML}

            <script>

                window.onload = function () {

                    window.print();

                };

                window.onafterprint = function () {

                    window.close();

                };

            <\/script>

        </body>

        </html>

    `);

    printWindow.document.close();

}


// ==========================================
// 20. BILLING — EVENT LISTENERS
// ==========================================

finalizeBillBtn.addEventListener(
    "click",
    finalizeBill
);


discountTypeInput.addEventListener(
    "change",
    () => {

        hideReceipt();

        checkoutId = null;

        renderBillSummary();

    }
);


discountValueInput.addEventListener(
    "input",
    () => {

        hideReceipt();

        checkoutId = null;

        renderBillSummary();

    }
);


paymentMethodInput.addEventListener(
    "change",
    () => {
        hideReceipt();
        checkoutId = null;
    }
);


printReceiptBtn.addEventListener(
    "click",
    printReceipt
);


logoutBtn.addEventListener(
    "click",
    async () => {
        const response = await fetch("/logout", {
            method: "POST",
            headers: csrfHeaders()
        });

        if (response.ok) {
            window.location.assign("/login");
        }
    }
);


// ==========================================
// 21. APPLICATION — INITIALIZATION
// ==========================================

async function initializeApp() {

    await loadProducts();

    await loadBillingProducts();

    renderCart();

}

initializeApp();
