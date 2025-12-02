// static/js/defi.js

document.addEventListener('DOMContentLoaded', () => {
  const placeholderIcon = '/static/icons/default.png';
  const COMMON_ASSETS = [
    { id: 0, name: 'Algorand', ticker: 'ALGO', decimals: 6, image: placeholderIcon },
    { id: 31566704, name: 'USD Coin', ticker: 'USDC', decimals: 6, image: placeholderIcon }
  ];

  const preloadedIcons = new Set();

  const state = {
    fromAsset: null,
    toAsset: null,
    mode: 'fixed_input',
    slippage: 0.5,
    fundingAddress: null,
    balances: {},
    currentQuote: null,
    activePercent: null,
    tokenModalSide: null,
    walletHoldings: [],
    lastSearch: { query: '', results: null }
  };

  const el = {
    assetSearch: document.getElementById('assetSearch'),
    assetDropdown: document.getElementById('assetDropdown'),
    assetDetails: document.getElementById('assetDetails'),
    quoteSummary: document.getElementById('quoteSummary'),
    swapFeedback: document.getElementById('swapFeedback'),
    fromAmount: document.getElementById('fromAmount'),
    toAmount: document.getElementById('toAmount'),
    fromBalance: document.getElementById('fromBalance'),
    toBalance: document.getElementById('toBalance'),
    percentButtons: document.querySelectorAll('#percentButtons button'),
    swapDirection: document.getElementById('swapDirectionButton'),
    modeInput: document.getElementById('modeExactIn'),
    modeOutput: document.getElementById('modeExactOut'),
    quoteButton: document.getElementById('quoteButton'),
    swapButton: document.getElementById('swapButton'),
    fromTokenButton: document.getElementById('fromTokenButton'),
    toTokenButton: document.getElementById('toTokenButton'),
    fromTokenIcon: document.getElementById('fromTokenIcon'),
    toTokenIcon: document.getElementById('toTokenIcon'),
    fromTokenSymbol: document.getElementById('fromTokenSymbol'),
    toTokenSymbol: document.getElementById('toTokenSymbol'),
    slippageButton: document.getElementById('slippageButton'),
    slippageMenu: document.getElementById('slippageMenu'),
    slippageValue: document.getElementById('slipValue'),
    customSlippageInput: document.getElementById('customSlippageInput'),
    applyCustomSlippage: document.getElementById('applyCustomSlippage'),
    tokenModal: document.getElementById('tokenModal'),
    tokenModalClose: document.getElementById('tokenModalClose'),
    tokenSearchInput: document.getElementById('tokenSearchInput'),
    tokenSearchResults: document.getElementById('tokenSearchResults'),
    slippageControl: document.getElementById('slippageControl'),
    swapConfirmModal: document.getElementById('swapConfirmModal'),
    swapConfirmMessage: document.getElementById('swapConfirmMessage'),
    swapConfirmExplorer: document.getElementById('swapConfirmExplorer'),
    swapConfirmClose: document.getElementById('swapConfirmClose')
  };

  let assetDropdownActive = false;
  let tokenSearchTimeout = null;
  let walletRefreshTimers = [];

  function getDecimals(asset) {
    if (!asset) return 6;
    if (typeof asset.decimals === 'number' && Number.isFinite(asset.decimals)) return asset.decimals;
    if (asset.decimals !== undefined && asset.decimals !== null) {
      const parsed = Number(asset.decimals);
      if (Number.isFinite(parsed)) return parsed;
    }
    return 6;
  }

  function isNFT(asset) {
    if (!asset) return false;
    if (asset.is_nft === true) return true;
    const decimals = Number(asset.decimals);
    const supply = Number(asset.total_supply ?? asset.circulating ?? asset.total ?? 0);
    if (decimals === 0 && supply === 1) return true;
    const ticker = (asset.ticker || asset.symbol || asset.unit_name || '').trim();
    if (/^\d+$/.test(ticker)) return true;
    return false;
  }

  function isLP(asset) {
    if (!asset) return false;
    // Explicit flags if provided by the source
    if (asset.is_lp === true || asset.is_pool === true || asset.pool === true || asset.liquidity_pool === true) return true;

    const parts = [asset.ticker, asset.symbol, asset.unit_name, asset.name, asset.project_name]
      .filter(Boolean)
      .map((s) => String(s).toUpperCase());
    if (!parts.length) return false;
    const text = parts.join(' ');

    // Heuristics for common AMM LP tokens on Algorand (Tinyman, Pact, etc.)
    const patterns = [
      /\bLP\b/,         // standalone LP token
      /-LP\b/,           // suffix -LP
      /\bLP-/,           // prefix LP-
      /\bPOOL\b/,
      /TMPOOL/,          // Tinyman pool indicator
      /TINYMAN/,
      /PACT\b|PACT\s*LP/,
      /ALGOFI/,
      /HUMBLE/,
      /FOLKS\s*AMM/,
      /COMETA/,
      /V2\s*POOL/,
      /POOL\s*TOKEN/
    ];
    return patterns.some((re) => re.test(text));
  }

  function normalizeIconUri(uri) {
    if (typeof uri !== 'string') return null;
    const trimmed = uri.trim();
    if (!trimmed) return null;
    if (trimmed.startsWith('ipfs://')) {
      return `https://ipfs.algonode.xyz/ipfs/${trimmed.slice(7)}`;
    }
    if (trimmed.startsWith('//')) {
      return `https:${trimmed}`;
    }
    if (/^(https?:|data:)/i.test(trimmed)) {
      return trimmed;
    }
    return null;
  }

  function resolveAssetIcon(source) {
    if (!source || typeof source !== 'object') return placeholderIcon;

    const candidates = [];
    const pushCandidate = (value) => {
      if (!value) return;
      if (typeof value === 'string') {
        candidates.push(value);
        return;
      }
      if (typeof value === 'object') {
        ['url', 'src', 'image', 'svg', 'light', 'default'].forEach((key) => {
          if (value[key]) pushCandidate(value[key]);
        });
      }
    };

    const directKeys = [
      'image',
      'image_url',
      'icon',
      'icon_url',
      'logo',
      'logo_url',
      'logoUri',
      'logo_uri',
      'thumbnail',
      'project_logo_url',
      'project_logo',
      'projectIcon',
      'asset_logo_url'
    ];

    directKeys.forEach((key) => pushCandidate(source[key]));

    if (source?.project) {
      directKeys.forEach((key) => pushCandidate(source.project[key]));
    }

    if (source?.metadata) {
      pushCandidate(source.metadata);
      directKeys.forEach((key) => pushCandidate(source.metadata[key]));
    }

    if (Array.isArray(source?.media)) {
      source.media.forEach(pushCandidate);
    }

    for (const candidate of candidates) {
      const normalized = normalizeIconUri(candidate);
      if (normalized) return normalized;
    }
    return placeholderIcon;
  }

  function preloadIcon(url) {
    if (!url || url === placeholderIcon) return;
    if (preloadedIcons.has(url)) return;
    const image = new Image();
    image.src = url;
    preloadedIcons.add(url);
  }

  function preloadAssetIcons(assets) {
    if (!Array.isArray(assets)) return;
    assets.forEach((asset) => {
      if (!asset) return;
      const url = typeof asset === 'string'
        ? asset
        : asset.image || resolveAssetIcon(asset);
      preloadIcon(url);
    });
  }

  function fetchAssetById(assetId) {
    const idStr = String(assetId);
    return fetch(`/defi/search_assets?q=${encodeURIComponent(idStr)}`)
      .then((res) => res.json())
      .then((results) => {
        if (!Array.isArray(results)) return null;
        const match = results.find((a) => Number(a.id ?? a.asset_id) === Number(assetId));
        if (!match) return null;
        return {
          id: Number(match.id ?? match.asset_id),
          name: match.name || match.project_name || match.ticker || `Asset ${assetId}`,
          ticker: match.ticker || match.symbol || match.unit_name || match.name,
          decimals: getDecimals(match),
          image: resolveAssetIcon(match),
          is_verified: Boolean(match.is_verified || match.verified)
        };
      })
      .catch(() => null);
  }

  function maybeForceChipIconsFromSearch() {
    const tasks = [];
    if (state.fromAsset && (!state.fromAsset.image || state.fromAsset.image === placeholderIcon)) {
      tasks.push(
        fetchAssetById(state.fromAsset.id).then((meta) => {
          if (meta && state.fromAsset && Number(state.fromAsset.id) === Number(meta.id)) {
            setToken('from', { ...state.fromAsset, image: meta.image }, { skipInvalidate: true });
            preloadIcon(meta.image);
          }
        })
      );
    }
    if (state.toAsset && (!state.toAsset.image || state.toAsset.image === placeholderIcon)) {
      tasks.push(
        fetchAssetById(state.toAsset.id).then((meta) => {
          if (meta && state.toAsset && Number(state.toAsset.id) === Number(meta.id)) {
            setToken('to', { ...state.toAsset, image: meta.image }, { skipInvalidate: true });
            preloadIcon(meta.image);
          }
        })
      );
    }
    return Promise.all(tasks);
  }

  function formatNumber(value, options = {}) {
    if (!Number.isFinite(value)) return '—';
    const formatter = new Intl.NumberFormat('en-US', {
      maximumFractionDigits: options.maximumFractionDigits ?? 6,
      minimumFractionDigits: options.minimumFractionDigits ?? 0
    });
    return formatter.format(value);
  }

  function formatUSD(value) {
    if (!Number.isFinite(value)) return '—';
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      maximumFractionDigits: 2
    }).format(value);
  }

  function clearElement(element) {
    element.innerHTML = '';
  }

  function buildAssetRow(asset) {
    const li = document.createElement('li');
    li.classList.add('defi-item');
    const imgUrl = asset.image || placeholderIcon;
    li.innerHTML = `
      <img src="${imgUrl}" alt="${asset.name}" />
      <span>
        <strong>${asset.name}</strong>
        (${asset.ticker || '—'}) [${asset.id}]
      </span>
    `;
    return li;
  }

  function showAssetDetails(asset) {
    const imageUrl = asset.image || placeholderIcon;
    const sanitize = (value, digits = 2) => {
      if (value === null || value === undefined) return 'N/A';
      const num = Number(value);
      if (!Number.isFinite(num)) return 'N/A';
      return num.toLocaleString(undefined, { maximumFractionDigits: digits });
    };
    let chartUrl = `https://vestige.fi/widget/${asset.id}/chart`;
    chartUrl += chartUrl.includes('?') ? '&noCookie=true' : '?noCookie=true';

    el.assetDetails.innerHTML = `
      <div class="defi-result-card">
        <div class="defi-top-section">
          <div class="defi-left-col">
            <img src="${imageUrl}" alt="${asset.name}" class="defi-result-image" />
            <div class="defi-result-title">
              <h3>${asset.name} (${asset.ticker || '—'})</h3>
              <small>ASA ID: ${asset.id}</small>
            </div>
          </div>
          <div class="defi-right-col">
            <table class="defi-result-table">
              <tr><td>Total Supply</td><td>${sanitize(asset.total_supply)}</td></tr>
              <tr><td>TVL (USD)</td><td>${sanitize(asset.tvl)}</td></tr>
              <tr><td>Volume (1d)</td><td>${sanitize(asset.volume1d)}</td></tr>
              <tr><td>Volume (7d)</td><td>${sanitize(asset.volume7d)}</td></tr>
              <tr><td>Market Cap</td><td>${sanitize(asset.market_cap)}</td></tr>
              <tr><td>Price (1h)</td><td>${sanitize(asset.price1h, 6)}</td></tr>
              <tr><td>Price (1d)</td><td>${sanitize(asset.price1d, 6)}</td></tr>
              <tr><td>Price (7d)</td><td>${sanitize(asset.price7d, 6)}</td></tr>
            </table>
          </div>
        </div>
        <div class="defi-chart-section">
          <h4>Price Chart</h4>
          <iframe
            id="defiChart"
            src="${chartUrl}"
            width="100%"
            height="300"
            style="border:none;"
            loading="lazy"
          ></iframe>
        </div>
      </div>
    `;
  }

  function handleAssetSearchInput(evt) {
    const query = evt.target.value.trim();
    if (query.length < 3) {
      clearElement(el.assetDropdown);
      assetDropdownActive = false;
      return;
    }

    fetch(`/defi/search_assets?q=${encodeURIComponent(query)}`)
      .then((res) => res.json())
      .then((results) => {
        if (results.error) {
          clearElement(el.assetDropdown);
          assetDropdownActive = false;
          return;
        }
        clearElement(el.assetDropdown);
        const filtered = (results || []).filter(a => !isNFT(a) && !isLP(a));
        filtered.forEach((asset) => {
          const li = buildAssetRow(asset);
          li.addEventListener('click', () => {
            showAssetDetails(asset);
            clearElement(el.assetDropdown);
            el.assetSearch.value = `${asset.name} (${asset.ticker || asset.id})`;
            assetDropdownActive = false;
          });
          el.assetDropdown.appendChild(li);
        });
        assetDropdownActive = filtered.length > 0;
      })
      .catch(() => {
        clearElement(el.assetDropdown);
        assetDropdownActive = false;
      });
  }

  function getBalanceForAsset(asset) {
    if (!asset) return null;
    const key = String(asset.id);
    if (key in state.balances) return state.balances[key];
    return null;
  }

  function updateBalanceDisplay(side) {
    const asset = side === 'from' ? state.fromAsset : state.toAsset;
    const balanceLabel = side === 'from' ? el.fromBalance : el.toBalance;
    const balance = getBalanceForAsset(asset);
    if (!asset || !balance) {
      balanceLabel.textContent = 'Balance: —';
      return;
    }
    const decimals = getDecimals(asset);
    const whole = balance.amount / Math.pow(10, decimals);
    balanceLabel.textContent = `Balance: ${formatNumber(whole, { maximumFractionDigits: decimals > 6 ? 6 : decimals })}`;
  }

  function createSectionHeader(text) {
    const li = document.createElement('li');
    li.classList.add('token-modal__section');
    li.textContent = text;
    return li;
  }

  function createEmptyRow(text) {
    const li = document.createElement('li');
    li.classList.add('token-modal__empty');
    li.textContent = text;
    return li;
  }

  function createTokenListItem(asset, { showHoldings = false } = {}) {
    const normalizedDecimals = getDecimals(asset);
    const icon = showHoldings
      ? (asset.image || asset.icon_url || resolveAssetIcon(asset))
      : resolveAssetIcon(asset);
    const normalized = {
      id: Number(asset.id),
      name: asset.name || asset.project_name || asset.project?.name || asset.ticker || `Asset ${asset.id}`,
      ticker: asset.ticker || asset.symbol || asset.unit_name || (asset.id === 0 ? 'ALGO' : `ASA ${asset.id}`),
      decimals: normalizedDecimals,
      image: icon
    };

    const li = document.createElement('li');
    li.classList.add('token-modal__item');

    const current = state.tokenModalSide === 'from' ? state.fromAsset : state.toAsset;
    if (current && Number(current.id) === normalized.id) {
      li.classList.add('selected');
    }

    const subtitle = normalized.id === 0
      ? 'Native ALGO'
      : `${normalized.name}${normalized.name ? ' · ' : ''}ASA ${normalized.id}`;

    let amountUnits = Number(asset.amount);
    if (!Number.isFinite(amountUnits)) {
      const rawMicro = Number(asset.amount_micro);
      amountUnits = Number.isFinite(rawMicro)
        ? rawMicro / Math.pow(10, normalizedDecimals)
        : 0;
    }

    const amountDisplay = showHoldings
      ? formatNumber(amountUnits, { maximumFractionDigits: Math.min(normalizedDecimals, 6) })
      : '';
    const usdDisplay = showHoldings && Number.isFinite(asset.usd_value)
      ? formatUSD(asset.usd_value)
      : '';

    li.innerHTML = `
      <div class="token-modal__item-left">
        <img src="${normalized.image}" alt="${normalized.ticker}" />
        <div>
          <div class="token-modal__symbol-row">
            <span class="token-symbol">${normalized.ticker}</span>
            ${asset.is_verified ? '<span class="token-verified">✔</span>' : ''}
          </div>
          <small>${subtitle}</small>
        </div>
      </div>
      <div class="token-modal__item-right">
        ${showHoldings ? `<span class="token-amount">${amountDisplay}</span>` : ''}
        ${showHoldings && usdDisplay ? `<span class="token-value">${usdDisplay}</span>` : ''}
      </div>
    `;

    li.dataset.asset = JSON.stringify(normalized);
    li.addEventListener('click', () => {
      handleTokenSelection(normalized);
    });

    return li;
  }

  function presentTokenModalContent(query = '', results = null) {
    const list = el.tokenSearchResults;
    clearElement(list);

    const holdings = state.walletHoldings;
    const existingIds = new Set(holdings.map((asset) => Number(asset.id)));

    if (query) {
      list.appendChild(createSectionHeader('Search Results'));
      const matches = Array.isArray(results) ? results : [];
      const filtered = matches.filter((asset) => !existingIds.has(Number(asset.id)));
      if (filtered.length) {
        filtered.forEach((asset) => {
          list.appendChild(createTokenListItem(asset));
        });
      } else {
        list.appendChild(createEmptyRow('No assets match your search.'));
      }
    }

    if (holdings.length) {
      list.appendChild(createSectionHeader(query ? 'Your Tokens' : 'Your Tokens'));
      holdings.forEach((asset) => {
        list.appendChild(createTokenListItem(asset, { showHoldings: true }));
      });
    } else if (!query) {
      list.appendChild(createEmptyRow('No wallet assets detected yet.'));
    }

    if (!query) {
      const popular = COMMON_ASSETS.filter((asset) => !existingIds.has(Number(asset.id)));
      if (popular.length) {
        list.appendChild(createSectionHeader('Popular Tokens'));
        popular.forEach((asset) => {
          list.appendChild(createTokenListItem(asset));
        });
      }
    }
  }

  function refreshWalletData() {
    return fetch('/defi/wallet_holdings')
      .then((res) => res.json())
      .then((data) => {
        const holdingsRaw = Array.isArray(data.assets) ? data.assets : [];
        const filteredRaw = holdingsRaw.filter((a) => !isNFT(a) && !isLP(a));
        state.walletHoldings = filteredRaw.map((asset) => ({
          id: Number(asset.id),
          name: asset.name || asset.ticker || asset.symbol || `Asset ${asset.id}`,
          ticker: asset.ticker || asset.symbol || asset.unit_name || asset.name,
          decimals: getDecimals(asset),
          amount: Number(asset.amount ?? 0),
          amount_display: Number(asset.amount ?? 0),
          amount_micro: Number(asset.amount_micro ?? 0),
          usd_value: Number.isFinite(Number(asset.usd_value)) ? Number(asset.usd_value) : null,
          price: Number.isFinite(Number(asset.price)) ? Number(asset.price) : null,
          image: resolveAssetIcon(asset),
          is_verified: Boolean(asset.is_verified)
        }));
        state.walletHoldings.sort((a, b) => (b.usd_value || 0) - (a.usd_value || 0));

        preloadAssetIcons(state.walletHoldings.map((asset) => asset.image));

        const balances = {};
        state.walletHoldings.forEach((asset) => {
          balances[String(asset.id)] = {
            amount: asset.amount_micro,
            decimals: asset.decimals
          };
        });
        state.balances = balances;
        updateBalanceDisplay('from');
        updateBalanceDisplay('to');

        ['from', 'to'].forEach((side) => {
          const current = state[`${side}Asset`];
          if (!current) return;
          const match = state.walletHoldings.find((asset) => Number(asset.id) === Number(current.id));
          if (match) {
            const preferCurrentImage = current.image && current.image !== placeholderIcon;
            const image = (!match.image || match.image === placeholderIcon) && preferCurrentImage
              ? current.image
              : match.image;
            setToken(side, {
              id: match.id,
              name: match.name,
              ticker: match.ticker,
              decimals: match.decimals,
              image
            }, { skipInvalidate: true });
          }
        });

        // If chips still show placeholders, try fetching icons via search by ID
        const needsFrom = state.fromAsset && state.fromAsset.image === placeholderIcon;
        const needsTo = state.toAsset && state.toAsset.image === placeholderIcon;
        if (needsFrom || needsTo) {
          maybeForceChipIconsFromSearch();
        }

        if (state.tokenModalSide) {
          presentTokenModalContent(state.lastSearch.query, state.lastSearch.results);
        }
      })
      .catch((err) => {
        console.warn('Failed to refresh wallet holdings', err);
        if (state.tokenModalSide) {
          presentTokenModalContent(state.lastSearch.query, state.lastSearch.results);
        }
      });
  }

  function scheduleWalletRefreshes(delays = [0, 2000, 5000]) {
    walletRefreshTimers.forEach((timer) => clearTimeout(timer));
    walletRefreshTimers = delays.map((delay) => setTimeout(() => {
      refreshWalletData();
    }, delay));
  }

  function loadFundingWallet() {
    fetch('/wallet/wallets')
      .then((res) => res.json())
      .then((data) => {
        if (!data || !Array.isArray(data.wallets) || data.wallets.length === 0) return;
        const funding = data.wallets[0];
        if (!funding.address) return;
        state.fundingAddress = funding.address;
      })
      .catch(() => {
        state.fundingAddress = null;
      })
      .finally(() => {
        scheduleWalletRefreshes([0]);
      });
  }

  function setToken(side, asset, options = {}) {
    if (!asset) return;
    const icon = resolveAssetIcon(asset);
    const data = {
      id: Number(asset.id),
      name: asset.name || asset.ticker || `Asset ${asset.id}`,
      ticker: asset.ticker || asset.symbol || (asset.id === 0 ? 'ALGO' : asset.name || `ASA ${asset.id}`),
      decimals: getDecimals(asset),
      image: icon || placeholderIcon
    };

    if (side === 'from') {
      state.fromAsset = data;
      el.fromTokenSymbol.textContent = data.ticker;
      el.fromTokenIcon.src = data.image;
      el.fromTokenIcon.alt = `${data.ticker} icon`;
    } else {
      state.toAsset = data;
      el.toTokenSymbol.textContent = data.ticker;
      el.toTokenIcon.src = data.image;
      el.toTokenIcon.alt = `${data.ticker} icon`;
    }

    updateBalanceDisplay(side);
    if (!options.skipInvalidate) invalidateQuote('Token changed. Fetch a new quote.');
  }

  function swapDirection() {
    const previousFrom = state.fromAsset;
    const previousTo = state.toAsset;
    const fromValue = el.fromAmount.value;
    const toValue = el.toAmount.value;

    setToken('from', previousTo || previousFrom, { skipInvalidate: true });
    setToken('to', previousFrom || previousTo, { skipInvalidate: true });

    if (state.mode === 'fixed_input') {
      el.fromAmount.value = toValue;
      el.toAmount.value = '';
    } else {
      el.toAmount.value = fromValue;
      el.fromAmount.value = '';
    }

    invalidateQuote('Tokens swapped. Fetch a new quote.');
  }

  function updateModeButtons() {
    el.modeInput.classList.toggle('active', state.mode === 'fixed_input');
    el.modeOutput.classList.toggle('active', state.mode === 'fixed_output');
  }

  function updateInputStates() {
    if (state.mode === 'fixed_input') {
      el.fromAmount.readOnly = false;
      el.toAmount.readOnly = true;
      el.toAmount.value = '';
    } else {
      el.fromAmount.readOnly = true;
      el.toAmount.readOnly = false;
      el.fromAmount.value = '';
    }
  }

  function setMode(mode) {
    if (mode === state.mode) return;
    state.mode = mode;
    updateModeButtons();
    updateInputStates();
    state.activePercent = null;
    updatePercentButtonStyles();
    invalidateQuote('Mode changed. Fetch a new quote.');
  }

  function updatePercentButtonStyles() {
    el.percentButtons.forEach((button) => {
      const pct = Number(button.dataset.percent);
      button.classList.toggle('active', state.activePercent === pct);
    });
  }

  function applyPercent(percent) {
    const targetAsset = state.mode === 'fixed_input' ? state.fromAsset : state.toAsset;
    const targetInput = state.mode === 'fixed_input' ? el.fromAmount : el.toAmount;
    const balance = getBalanceForAsset(targetAsset);
    if (!balance || !targetAsset) return;
    const decimals = getDecimals(targetAsset);
    const whole = balance.amount / Math.pow(10, decimals);
    const value = percent === 100 ? whole : (whole * percent) / 100;
    targetInput.value = value ? value.toFixed(Math.min(decimals, 6)).replace(/\.0+$/, '') : '';
    state.activePercent = percent;
    updatePercentButtonStyles();
    invalidateQuote('Amount changed. Fetch a new quote.');
  }

  function toggleSlippageMenu() {
    el.slippageMenu.classList.toggle('hidden');
  }

  function closeSlippageMenu() {
    el.slippageMenu.classList.add('hidden');
  }

  function setSlippage(value) {
    state.slippage = value;
    el.slippageValue.textContent = `${value}%`;
    el.customSlippageInput.value = '';
    Array.from(el.slippageMenu.querySelectorAll('button[data-slippage]')).forEach((btn) => {
      btn.classList.toggle('active', Number(btn.dataset.slippage) === value);
    });
    closeSlippageMenu();
  }

  function invalidateQuote(message) {
    state.currentQuote = null;
    el.quoteSummary.textContent = message || 'Enter an amount to fetch the latest Deflex quote.';
    if (state.mode === 'fixed_input') {
      el.toAmount.value = '';
    } else {
      el.fromAmount.value = '';
    }
    el.swapFeedback.textContent = '';
    el.swapFeedback.className = 'swap-feedback';
  }

  function updateQuoteSummary(data) {
    const priceImpact = Number(data.priceImpact ?? data.userPriceImpact);
    const usdIn = Number(data.usdIn);
    const usdOut = Number(data.usdOut);
    const paths = Array.isArray(data.paths) ? data.paths : [];
    const route = paths.length ? paths.map((p) => (p.protocol || p.name || 'Route')).join(' → ') : 'Single hop';

    el.quoteSummary.innerHTML = `
      <div><strong>Route:</strong> ${route}</div>
      <div><strong>Price impact:</strong> ${Number.isFinite(priceImpact) ? priceImpact.toFixed(2) + '%' : '—'}</div>
      <div><strong>USD In:</strong> ${formatUSD(usdIn)}</div>
      <div><strong>USD Out:</strong> ${formatUSD(usdOut)}</div>
      <div><strong>Raw quote:</strong> ${formatNumber(Number(data.quote || 0))}</div>
    `;
  }

  function fetchQuote() {
    if (!state.fromAsset || !state.toAsset) {
      el.quoteSummary.textContent = 'Pick both tokens before fetching a quote.';
      return;
    }

    const activeInput = state.mode === 'fixed_input' ? el.fromAmount : el.toAmount;
    const amount = Number(activeInput.value);
    if (!Number.isFinite(amount) || amount <= 0) {
      el.quoteSummary.textContent = 'Enter a valid amount greater than zero.';
      return;
    }

    const decimals = getDecimals(state.mode === 'fixed_input' ? state.fromAsset : state.toAsset);
    const microAmount = Math.round(amount * Math.pow(10, decimals));
    if (!Number.isFinite(microAmount) || microAmount <= 0) {
      el.quoteSummary.textContent = 'Unable to calculate amount for quote.';
      return;
    }

    const params = new URLSearchParams({
      from_id: state.fromAsset.id,
      to_id: state.toAsset.id,
      amount: microAmount,
      mode: state.mode
    }).toString();

    el.quoteSummary.textContent = 'Fetching Deflex quote…';

    fetch(`/defi/get_deflex_quote?${params}`)
      .then((res) => res.json())
      .then((data) => {
        if (data.error) {
          el.quoteSummary.textContent = `Error: ${data.error}`;
          state.currentQuote = null;
          return;
        }
        state.currentQuote = data;
        if (state.mode === 'fixed_input') {
          const toDecimals = getDecimals(state.toAsset);
          const value = Number(data.quote || 0) / Math.pow(10, toDecimals);
          el.toAmount.value = value ? value.toFixed(Math.min(toDecimals, 6)).replace(/\.0+$/, '') : '0';
        } else {
          const fromDecimals = getDecimals(state.fromAsset);
          const value = Number(data.quote || 0) / Math.pow(10, fromDecimals);
          el.fromAmount.value = value ? value.toFixed(Math.min(fromDecimals, 6)).replace(/\.0+$/, '') : '0';
        }
        updateQuoteSummary(data);
      })
      .catch((err) => {
        console.error('Quote error', err);
        el.quoteSummary.textContent = 'Quote request failed. Try again.';
        state.currentQuote = null;
      });
  }

  function showSwapConfirmation(txId) {
    if (txId) {
      const shortId = txId.length > 18 ? `${txId.slice(0, 6)}…${txId.slice(-6)}` : txId;
      el.swapConfirmMessage.textContent = `Transaction ID: ${shortId}`;
      el.swapConfirmMessage.title = txId;
      el.swapConfirmExplorer.href = `https://explorer.perawallet.app/tx/${txId}`;
      el.swapConfirmExplorer.style.display = 'inline-flex';
    } else {
      el.swapConfirmMessage.textContent = 'Swap submitted.';
      el.swapConfirmMessage.removeAttribute('title');
      el.swapConfirmExplorer.href = '#';
      el.swapConfirmExplorer.style.display = 'none';
    }
    el.swapConfirmModal.classList.remove('hidden');
  }

  function hideSwapConfirmation() {
    el.swapConfirmModal.classList.add('hidden');
  }

  function executeSwap() {
    if (!state.fromAsset || !state.toAsset) {
      el.swapFeedback.textContent = 'Select both tokens before swapping.';
      el.swapFeedback.className = 'swap-feedback error';
      return;
    }

    const amountInput = state.mode === 'fixed_input' ? el.fromAmount : el.toAmount;
    const amount = Number(amountInput.value);
    if (!Number.isFinite(amount) || amount <= 0) {
      el.swapFeedback.textContent = 'Enter a valid amount before swapping.';
      el.swapFeedback.className = 'swap-feedback error';
      return;
    }

    el.swapButton.disabled = true;
    el.swapFeedback.textContent = 'Submitting swap…';
    el.swapFeedback.className = 'swap-feedback';

    fetch('/defi/execute_swap', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        from_id: state.fromAsset.id,
        to_id: state.toAsset.id,
        amount,
        mode: state.mode,
        slippage: state.slippage
      })
    })
      .then((res) => res.json().then((data) => ({ ok: res.ok, data })))
      .then(({ ok, data }) => {
        if (!ok || data.error) {
          throw new Error(data.error || 'Swap failed');
        }
        const txId = data.txId || data.txid || '';
        el.swapFeedback.textContent = 'Swap submitted.';
        el.swapFeedback.className = 'swap-feedback success';
        scheduleWalletRefreshes();
        invalidateQuote('Swap submitted. Fetch a new quote for the next trade.');
        amountInput.value = '';
        showSwapConfirmation(txId);
      })
      .catch((err) => {
        el.swapFeedback.textContent = `Swap error: ${err.message}`;
        el.swapFeedback.className = 'swap-feedback error';
      })
      .finally(() => {
        el.swapButton.disabled = false;
      });
  }

  function openTokenModal(side) {
    state.tokenModalSide = side;
    state.lastSearch = { query: '', results: null };
    el.tokenModal.classList.remove('hidden');
    el.tokenSearchInput.value = '';
    presentTokenModalContent('', null);
    el.tokenSearchInput.focus();
    preloadAssetIcons(state.walletHoldings.map((asset) => asset.image));
    scheduleWalletRefreshes([0]);
  }

  function closeTokenModal() {
    state.tokenModalSide = null;
    el.tokenModal.classList.add('hidden');
    clearElement(el.tokenSearchResults);
    state.lastSearch = { query: '', results: null };
  }

  function performTokenSearch(query) {
    const trimmed = query.trim();
    if (!trimmed || trimmed.length < 3) {
      state.lastSearch = { query: '', results: null };
      presentTokenModalContent('', null);
      return;
    }

    fetch(`/defi/search_assets?q=${encodeURIComponent(trimmed)}`)
      .then((res) => res.json())
      .then((results) => {
        if (results.error) {
          state.lastSearch = { query: trimmed, results: [] };
          presentTokenModalContent(trimmed, []);
          return;
        }
        const normalized = results
          .filter((asset) => !isNFT(asset) && !isLP(asset))
          .slice(0, 100)
          .map((asset) => ({
            id: Number(asset.id ?? asset.asset_id),
            name: asset.name || asset.project_name || asset.project?.name || asset.ticker || `Asset ${asset.id}`,
            ticker: asset.ticker || asset.symbol || asset.unit_name || asset.short_name || asset.name,
            decimals: getDecimals(asset),
            image: resolveAssetIcon(asset),
            is_verified: Boolean(asset.is_verified || asset.verified)
          }));
        state.lastSearch = { query: trimmed, results: normalized };
        presentTokenModalContent(trimmed, normalized);
      })
      .catch(() => {
        state.lastSearch = { query: trimmed, results: [] };
        presentTokenModalContent(trimmed, []);
      });
  }

  function handleTokenSelection(asset) {
    if (!state.tokenModalSide) return;
    const otherAsset = state.tokenModalSide === 'from' ? state.toAsset : state.fromAsset;
    if (otherAsset && Number(otherAsset.id) === Number(asset.id)) {
      swapDirection();
    } else {
      setToken(state.tokenModalSide, asset);
    }
    closeTokenModal();
  }
  
  // ── Event bindings ──
  el.assetSearch.addEventListener('input', handleAssetSearchInput);

  el.fromAmount.addEventListener('input', () => {
    if (state.mode === 'fixed_input') {
      state.activePercent = null;
      updatePercentButtonStyles();
      invalidateQuote('Amount changed. Fetch a new quote.');
    }
  });

  el.toAmount.addEventListener('input', () => {
    if (state.mode === 'fixed_output') {
      state.activePercent = null;
      updatePercentButtonStyles();
      invalidateQuote('Amount changed. Fetch a new quote.');
    }
  });

  el.percentButtons.forEach((button) => {
    button.addEventListener('click', () => {
      applyPercent(Number(button.dataset.percent));
    });
  });

  el.swapDirection.addEventListener('click', swapDirection);

  el.modeInput.addEventListener('click', () => setMode('fixed_input'));
  el.modeOutput.addEventListener('click', () => setMode('fixed_output'));

  el.slippageButton.addEventListener('click', (evt) => {
    evt.stopPropagation();
    toggleSlippageMenu();
  });

  Array.from(el.slippageMenu.querySelectorAll('button[data-slippage]')).forEach((button) => {
    button.addEventListener('click', () => {
      setSlippage(Number(button.dataset.slippage));
    });
  });

  el.applyCustomSlippage.addEventListener('click', () => {
    const value = Number(el.customSlippageInput.value);
    if (!Number.isFinite(value) || value <= 0) return;
    setSlippage(Number(value.toFixed(2)));
  });

  el.quoteButton.addEventListener('click', fetchQuote);
  el.swapButton.addEventListener('click', executeSwap);

  el.fromTokenButton.addEventListener('click', () => openTokenModal('from'));
  el.toTokenButton.addEventListener('click', () => openTokenModal('to'));
  el.tokenModalClose.addEventListener('click', closeTokenModal);

  el.tokenSearchInput.addEventListener('input', (evt) => {
    const query = evt.target.value;
    clearTimeout(tokenSearchTimeout);
    tokenSearchTimeout = setTimeout(() => performTokenSearch(query), 200);
  });

  document.addEventListener('click', (evt) => {
    if (assetDropdownActive && !evt.target.closest('#assetSearch') && !evt.target.closest('#assetDropdown')) {
      clearElement(el.assetDropdown);
      assetDropdownActive = false;
    }
    if (!evt.target.closest('#slippageControl')) {
      closeSlippageMenu();
    }
    // Only close if we actually click *on the modal overlay itself*
    if (
     state.tokenModalSide &&
     evt.target === el.tokenModal
    ) {
     closeTokenModal();
    }
  });

  document.addEventListener('keydown', (evt) => {
    if (evt.key === 'Escape') {
      if (state.tokenModalSide) {
        closeTokenModal();
      }
      if (!el.swapConfirmModal.classList.contains('hidden')) {
        hideSwapConfirmation();
      }
    }
  });

  el.swapConfirmClose.addEventListener('click', hideSwapConfirmation);
  el.swapConfirmModal.addEventListener('click', (evt) => {
    if (evt.target === el.swapConfirmModal) {
      hideSwapConfirmation();
    }
  });

  // ── Initialization ──
  setToken('from', COMMON_ASSETS[1], { skipInvalidate: true });
  setToken('to', COMMON_ASSETS[0], { skipInvalidate: true });
  updateModeButtons();
  updateInputStates();
  loadFundingWallet();
  // Force initial icon fetch for default chips if needed
  maybeForceChipIconsFromSearch();
  invalidateQuote('Enter an amount to fetch the latest Deflex quote.');
});
