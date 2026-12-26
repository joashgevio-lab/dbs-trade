package com.dbstrade.app.feature.auth

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.dbstrade.app.R
import com.dbstrade.app.core.ui.theme.*
import com.dbstrade.app.feature.AppUiState

@Composable
fun LoginScreen(
    uiState: AppUiState,
    onLogin: (String, String) -> Unit,
    onRegister: (String, String, String) -> Unit,
    onUpdateServerUrl: (String) -> Unit
) {
    var isRegisterMode by remember { mutableStateOf(false) }
    var email by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var fullName by remember { mutableStateOf("") }
    var serverUrl by remember(uiState.apiBaseUrl) { mutableStateOf(uiState.apiBaseUrl) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(DbsNavyDeep)
            .verticalScroll(rememberScrollState())
            .padding(24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center
    ) {
        Image(
            painter = painterResource(id = R.drawable.dbs_trade_splash_logo),
            contentDescription = "DBS TRADE Official Logo",
            modifier = Modifier.size(132.dp)
        )
        Spacer(Modifier.height(12.dp))
        Text(
            text = "DBS TRADE",
            style = MaterialTheme.typography.headlineMedium,
            color = DbsTextPrimary,
            fontWeight = FontWeight.ExtraBold
        )
        Text(
            text = "Android Control Center • XAUUSD • Pending Limit Only",
            style = MaterialTheme.typography.bodySmall,
            color = DbsCyanPrimary
        )
        Spacer(Modifier.height(24.dp))

        if (uiState.errorBanner != null) {
            Text(text = uiState.errorBanner, color = DbsRedDanger, style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(8.dp))
        }
        if (uiState.infoBanner != null) {
            Text(text = uiState.infoBanner, color = DbsEmeraldAccent, style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(8.dp))
        }

        OutlinedTextField(
            value = serverUrl,
            onValueChange = { serverUrl = it },
            label = { Text("Backend HTTPS API URL") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(8.dp))
        if (isRegisterMode) {
            OutlinedTextField(
                value = fullName,
                onValueChange = { fullName = it },
                label = { Text("Nama Lengkap") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Spacer(Modifier.height(8.dp))
        }
        OutlinedTextField(
            value = email,
            onValueChange = { email = it },
            label = { Text("Email") },
            singleLine = true,
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(8.dp))
        OutlinedTextField(
            value = password,
            onValueChange = { password = it },
            label = { Text("Password (min 8 karakter)") },
            visualTransformation = PasswordVisualTransformation(),
            singleLine = true,
            modifier = Modifier.fillMaxWidth()
        )
        Spacer(Modifier.height(16.dp))

        Button(
            onClick = {
                onUpdateServerUrl(serverUrl)
                if (isRegisterMode) onRegister(email, password, fullName) else onLogin(email, password)
            },
            enabled = !uiState.isLoading && email.isNotBlank() && password.length >= 8,
            modifier = Modifier.fillMaxWidth().height(50.dp)
        ) {
            Text(if (uiState.isLoading) "Memproses..." else if (isRegisterMode) "Daftar Akun DBS TRADE" else "Masuk ke DBS TRADE")
        }

        TextButton(onClick = { isRegisterMode = !isRegisterMode }) {
            Text(
                if (isRegisterMode) "Sudah punya akun? Masuk" else "Belum punya akun? Daftar Baru",
                color = DbsCyanPrimary
            )
        }
    }
}
